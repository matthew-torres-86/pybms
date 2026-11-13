"""Graphics REST API routes."""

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
    # Convert widgets to JSON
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
    graphic.widgets = json.loads(graphic.widgets)
    return graphic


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
    
    # Allow owner, admin, or published graphics
    is_owner = graphic.created_by == user.id
    is_admin = user.role == "admin"
    is_public = graphic.is_published
    
    if not (is_owner or is_admin or is_public):
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Parse widgets
    graphic.widgets = json.loads(graphic.widgets)
    return graphic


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
    
    # Parse widgets
    graphic.widgets = json.loads(graphic.widgets)
    return graphic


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
    
    # Parse widgets
    graphic.widgets = json.loads(graphic.widgets)
    return graphic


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
    
    # Convert widgets if provided - serialize to JSON
    widgets_json = None
    if req.widgets is not None:
        widgets_json = json.dumps(req.widgets)
    widgets_json = None
    if req.widgets is not None:
        # Handle both list of dicts and Pydantic models
        if isinstance(req.widgets, list):
            if len(req.widgets) > 0 and hasattr(req.widgets[0], 'model_dump'):
                widgets_json = json.dumps([w.model_dump() for w in req.widgets])
            else:
                widgets_json = json.dumps(req.widgets)
        else:
            widgets_json = json.dumps(req.widgets)
    
    graphic = await update_graphic(
        db,
        graphic_id,
        name=req.name,
        description=req.description,
        svg_background=req.svg_background,
        widgets=widgets_json,
        updated_by=user.id,
    )
    
    # Parse widgets for response
    graphic.widgets = json.loads(graphic.widgets)
    return graphic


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
    
    # Parse widgets for response
    dup.widgets = json.loads(dup.widgets)
    return dup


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
    
    # Return SVG as content
    from fastapi.responses import Response
    return Response(content=graphic.svg_background, media_type="image/svg+xml")


__all__ = ["router"]
