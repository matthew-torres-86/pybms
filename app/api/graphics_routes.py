"""
Graphics REST API routes with comprehensive validation.
"""

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import get_db
from app.db.models import User, Graphic
from app.db.crud.graphics import (
    create_graphic,
    get_graphic_by_id,
    get_graphic_by_slug,
    update_graphic,
    delete_graphic,
    duplicate_graphic,
    list_graphics,
    toggle_published,
)
from app.auth.dependencies import get_current_user
from app.graphics.models import (
    GraphicCreate,
    GraphicUpdate,
    GraphicResponse,
    GraphicListResponse,
    GraphicStore,
)

router = APIRouter(prefix="/api/graphics", tags=["graphics"])


@router.get("", response_model=list[GraphicListResponse])
async def list_public_graphics(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    """List all published graphics (public endpoint)."""
    graphics = await list_graphics(db, published_only=True, skip=skip, limit=limit)
    return graphics


@router.get("/user/my-graphics", response_model=list[GraphicListResponse])
async def list_my_graphics(
    user: User = Depends(get_current_user),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    """List graphics created by current user (all, published and unpublished)."""
    graphics = await list_graphics(
        db,
        created_by=user.id,
        published_only=False,
        skip=skip,
        limit=limit,
    )
    return graphics


@router.post("", response_model=GraphicResponse)
async def create_new_graphic(
    req: GraphicCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new graphic. Requires authentication."""
    # Serialize widgets to JSON
    widgets_json = json.dumps([w.model_dump() for w in req.widgets])
    
    graphic = await create_graphic(
        db,
        name=req.name,
        description=req.description,
        svg_background=req.svg_background,
        widgets=widgets_json,
        created_by=user.id,
    )
    
    # Parse widgets back for response
    store = GraphicStore(widgets_json=graphic.widgets)
    graphic.widgets_parsed = store.to_widgets()
    
    return GraphicResponse(
        id=graphic.id,
        name=graphic.name,
        slug=graphic.slug,
        description=graphic.description,
        svg_background=graphic.svg_background,
        widgets=store.to_widgets(),
        is_published=graphic.is_published,
        created_by=graphic.created_by,
        updated_by=graphic.updated_by,
        created_at=graphic.created_at,
        updated_at=graphic.updated_at,
    )


@router.get("/{graphic_id}", response_model=GraphicResponse)
async def get_graphic(
    graphic_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a graphic by ID. Requires being owner or admin, or graphic must be published."""
    graphic = await get_graphic_by_id(db, graphic_id)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    # Check permissions
    is_owner = graphic.created_by == user.id
    is_admin = user.role == "admin"
    is_public = graphic.is_published
    
    if not (is_owner or is_admin or is_public):
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Parse widgets
    store = GraphicStore(widgets_json=graphic.widgets)
    return GraphicResponse(
        id=graphic.id,
        name=graphic.name,
        slug=graphic.slug,
        description=graphic.description,
        svg_background=graphic.svg_background,
        widgets=store.to_widgets(),
        is_published=graphic.is_published,
        created_by=graphic.created_by,
        updated_by=graphic.updated_by,
        created_at=graphic.created_at,
        updated_at=graphic.updated_at,
    )


@router.get("/public/{graphic_id}", response_model=GraphicResponse)
async def get_public_graphic(
    graphic_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Get a published graphic by ID (public endpoint)."""
    graphic = await get_graphic_by_id(db, graphic_id)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    if not graphic.is_published:
        raise HTTPException(status_code=403, detail="Graphic not published")
    
    store = GraphicStore(widgets_json=graphic.widgets)
    return GraphicResponse(
        id=graphic.id,
        name=graphic.name,
        slug=graphic.slug,
        description=graphic.description,
        svg_background=graphic.svg_background,
        widgets=store.to_widgets(),
        is_published=graphic.is_published,
        created_by=graphic.created_by,
        updated_by=graphic.updated_by,
        created_at=graphic.created_at,
        updated_at=graphic.updated_at,
    )


@router.get("/by-slug/{slug}", response_model=GraphicResponse)
async def get_graphic_by_slug_endpoint(
    slug: str,
    db: AsyncSession = Depends(get_db),
):
    """Get a graphic by slug. Public endpoint - returns only if published."""
    graphic = await get_graphic_by_slug(db, slug)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    if not graphic.is_published:
        raise HTTPException(status_code=403, detail="Graphic not published")
    
    store = GraphicStore(widgets_json=graphic.widgets)
    return GraphicResponse(
        id=graphic.id,
        name=graphic.name,
        slug=graphic.slug,
        description=graphic.description,
        svg_background=graphic.svg_background,
        widgets=store.to_widgets(),
        is_published=graphic.is_published,
        created_by=graphic.created_by,
        updated_by=graphic.updated_by,
        created_at=graphic.created_at,
        updated_at=graphic.updated_at,
    )


@router.put("/{graphic_id}", response_model=GraphicResponse)
async def update_graphic_endpoint(
    graphic_id: int,
    req: GraphicUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a graphic. Requires being the owner or admin."""
    graphic = await get_graphic_by_id(db, graphic_id)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    # Check permissions
    if graphic.created_by != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only owner or admin can update")
    
    # Prepare update data
    update_kwargs = {
        "name": req.name,
        "description": req.description,
        "svg_background": req.svg_background,
        "updated_by": user.id,
    }
    
    # Handle widgets - serialize to JSON string
    if req.widgets is not None:
        update_kwargs["widgets"] = json.dumps([w.model_dump() for w in req.widgets])
    
    graphic = await update_graphic(db, graphic_id, **update_kwargs)
    
    store = GraphicStore(widgets_json=graphic.widgets)
    return GraphicResponse(
        id=graphic.id,
        name=graphic.name,
        slug=graphic.slug,
        description=graphic.description,
        svg_background=graphic.svg_background,
        widgets=store.to_widgets(),
        is_published=graphic.is_published,
        created_by=graphic.created_by,
        updated_by=graphic.updated_by,
        created_at=graphic.created_at,
        updated_at=graphic.updated_at,
    )


@router.delete("/{graphic_id}")
async def delete_graphic_endpoint(
    graphic_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a graphic. Requires being the owner or admin."""
    graphic = await get_graphic_by_id(db, graphic_id)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    # Check permissions
    if graphic.created_by != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only owner or admin can delete")
    
    await delete_graphic(db, graphic_id)
    
    return {"status": "ok", "message": f"Graphic {graphic_id} deleted"}


@router.post("/{graphic_id}/duplicate", response_model=GraphicResponse)
async def duplicate_graphic_endpoint(
    graphic_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Duplicate a graphic. Requires authentication."""
    graphic = await get_graphic_by_id(db, graphic_id)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    # Create a copy
    dup = await duplicate_graphic(db, graphic_id, user.id)
    
    store = GraphicStore(widgets_json=dup.widgets)
    return GraphicResponse(
        id=dup.id,
        name=dup.name,
        slug=dup.slug,
        description=dup.description,
        svg_background=dup.svg_background,
        widgets=store.to_widgets(),
        is_published=dup.is_published,
        created_by=dup.created_by,
        updated_by=dup.updated_by,
        created_at=dup.created_at,
        updated_at=dup.updated_at,
    )


@router.post("/{graphic_id}/publish")
async def toggle_publish(
    graphic_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Toggle publish status. Requires being the owner or admin."""
    graphic = await get_graphic_by_id(db, graphic_id)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    # Check permissions
    if graphic.created_by != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only owner or admin can publish")
    
    graphic = await toggle_published(db, graphic_id)
    
    return {
        "status": "ok",
        "graphic_id": graphic.id,
        "is_published": graphic.is_published,
    }


@router.get("/{graphic_id}/preview")
async def get_preview(
    graphic_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get graphic SVG preview. Owner/admin can preview drafts, others see published only."""
    graphic = await get_graphic_by_id(db, graphic_id)
    
    if not graphic:
        raise HTTPException(status_code=404, detail="Graphic not found")
    
    # Check permissions
    is_owner = graphic.created_by == user.id
    is_admin = user.role == "admin"
    is_published = graphic.is_published
    
    if not (is_owner or is_admin or is_published):
        raise HTTPException(status_code=403, detail="Access denied")
    
    from fastapi.responses import Response
    return Response(content=graphic.svg_background, media_type="image/svg+xml")


__all__ = ["router"]
