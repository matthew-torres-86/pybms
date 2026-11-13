"""
CRUD operations for graphics.
"""

import json
from typing import Optional, List

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Graphic, User


async def _generate_unique_slug(db: AsyncSession, base_slug: str) -> str:
    """Generate a unique slug by appending a counter if needed."""
    # Check if base slug exists
    existing = await db.scalar(select(Graphic).where(Graphic.slug == base_slug))
    if not existing:
        return base_slug
    
    # Find the highest counter for this slug pattern
    counter = 1
    while True:
        candidate_slug = f"{base_slug}-{counter}"
        existing = await db.scalar(select(Graphic).where(Graphic.slug == candidate_slug))
        if not existing:
            return candidate_slug
        counter += 1


async def create_graphic(
    db: AsyncSession,
    name: str,
    description: Optional[str],
    svg_background: str,
    widgets: str,  # JSON string
    created_by: int,
) -> Graphic:
    """Create a new graphic."""
    # Ensure widgets is a string
    if not isinstance(widgets, str):
        widgets = json.dumps(widgets) if widgets else "[]"
    
    # Generate slug from name with uniqueness check
    base_slug = name.lower().replace(" ", "-").replace("/", "-")
    slug = await _generate_unique_slug(db, base_slug)
    
    graphic = Graphic(
        name=name,
        slug=slug,
        description=description,
        svg_background=svg_background,
        widgets=widgets,
        created_by=created_by,
    )
    
    db.add(graphic)
    await db.commit()
    await db.refresh(graphic)
    return graphic


async def get_graphic_by_id(db: AsyncSession, graphic_id: int) -> Optional[Graphic]:
    """Get a graphic by ID."""
    return await db.scalar(select(Graphic).where(Graphic.id == graphic_id))


async def get_graphic_by_slug(db: AsyncSession, slug: str) -> Optional[Graphic]:
    """Get a graphic by slug."""
    return await db.scalar(select(Graphic).where(Graphic.slug == slug))


async def list_graphics(
    db: AsyncSession,
    published_only: bool = False,
    created_by: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
) -> List[Graphic]:
    """List graphics with optional filters."""
    query = select(Graphic)
    
    if published_only:
        query = query.where(Graphic.is_published == True)
    
    if created_by is not None:
        query = query.where(Graphic.created_by == created_by)
    
    query = query.offset(skip).limit(limit).order_by(Graphic.created_at.desc())
    
    result = await db.execute(query)
    return result.scalars().all()


async def update_graphic(
    db: AsyncSession,
    graphic_id: int,
    name: Optional[str] = None,
    description: Optional[str] = None,
    svg_background: Optional[str] = None,
    widgets: Optional[str] = None,
    updated_by: Optional[int] = None,
) -> Optional[Graphic]:
    """Update a graphic."""
    graphic = await get_graphic_by_id(db, graphic_id)
    if not graphic:
        return None
    
    if name is not None:
        graphic.name = name
        # Only update slug if name changed and new slug doesn't conflict
        base_slug = name.lower().replace(" ", "-").replace("/", "-")
        # Check if this new slug conflicts with another graphic
        existing = await db.scalar(
            select(Graphic).where(
                and_(
                    Graphic.slug == base_slug,
                    Graphic.id != graphic_id
                )
            )
        )
        if not existing:
            graphic.slug = base_slug
        else:
            # Generate unique slug
            graphic.slug = await _generate_unique_slug(db, base_slug)
    
    if description is not None:
        graphic.description = description
    
    if svg_background is not None:
        graphic.svg_background = svg_background
    
    if widgets is not None:
        # Ensure widgets is always a JSON string
        if not isinstance(widgets, str):
            widgets = json.dumps(widgets) if widgets else "[]"
        graphic.widgets = widgets
    
    if updated_by is not None:
        graphic.updated_by = updated_by
    
    await db.commit()
    await db.refresh(graphic)
    return graphic


async def delete_graphic(db: AsyncSession, graphic_id: int) -> bool:
    """Delete a graphic."""
    graphic = await get_graphic_by_id(db, graphic_id)
    if not graphic:
        return False
    
    await db.delete(graphic)
    await db.commit()
    return True


async def duplicate_graphic(
    db: AsyncSession,
    graphic_id: int,
    new_created_by: int,
) -> Optional[Graphic]:
    """Duplicate an existing graphic."""
    original = await get_graphic_by_id(db, graphic_id)
    if not original:
        return None
    
    # Create copy with new name
    new_name = f"{original.name} (Copy)"
    base_slug = new_name.lower().replace(" ", "-").replace("/", "-")
    new_slug = await _generate_unique_slug(db, base_slug)
    
    duplicate = Graphic(
        name=new_name,
        slug=new_slug,
        description=original.description,
        svg_background=original.svg_background,
        widgets=original.widgets,  # Copy widgets as-is (already JSON)
        created_by=new_created_by,
    )
    
    db.add(duplicate)
    await db.commit()
    await db.refresh(duplicate)
    return duplicate


async def toggle_published(db: AsyncSession, graphic_id: int) -> Optional[Graphic]:
    """Toggle a graphic's published status."""
    graphic = await get_graphic_by_id(db, graphic_id)
    if not graphic:
        return None
    
    graphic.is_published = not graphic.is_published
    await db.commit()
    await db.refresh(graphic)
    return graphic


__all__ = [
    "create_graphic",
    "get_graphic_by_id",
    "get_graphic_by_slug",
    "list_graphics",
    "update_graphic",
    "delete_graphic",
    "duplicate_graphic",
    "toggle_published",
]
