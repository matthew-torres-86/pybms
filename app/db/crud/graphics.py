"""
Graphics CRUD operations.
"""

import re
import json
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Graphic


def generate_slug(name: str) -> str:
    """Generate URL-safe slug from name."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug


async def get_graphic_by_id(db: AsyncSession, graphic_id: int) -> Optional[Graphic]:
    """Get graphic by ID."""
    result = await db.execute(select(Graphic).where(Graphic.id == graphic_id))
    return result.scalar_one_or_none()


async def get_graphic_by_slug(db: AsyncSession, slug: str) -> Optional[Graphic]:
    """Get graphic by slug."""
    result = await db.execute(select(Graphic).where(Graphic.slug == slug))
    return result.scalar_one_or_none()


async def create_graphic(
    db: AsyncSession,
    name: str,
    created_by: int,
    description: Optional[str] = None,
    svg_background: str = "",
    widgets: str = "[]",
    is_published: bool = False,
) -> Graphic:
    """Create a new graphic."""
    slug = generate_slug(name)
    
    # Handle slug conflicts by appending number
    counter = 2
    original_slug = slug
    while await get_graphic_by_slug(db, slug):
        slug = f"{original_slug}-{counter}"
        counter += 1
    
    graphic = Graphic(
        name=name,
        slug=slug,
        description=description,
        svg_background=svg_background,
        widgets=widgets,
        is_published=is_published,
        created_by=created_by,
    )
    db.add(graphic)
    await db.flush()
    await db.commit()
    await db.refresh(graphic)
    await db.commit()
    return graphic


async def update_graphic(
    db: AsyncSession,
    graphic_id: int,
    name: Optional[str] = None,
    description: Optional[str] = None,
    svg_background: Optional[str] = None,
    widgets: Optional[str] = None,
    is_published: Optional[bool] = None,
    updated_by: Optional[int] = None,
) -> Optional[Graphic]:
    """Update a graphic."""
    graphic = await get_graphic_by_id(db, graphic_id)
    if not graphic:
        return None
    
    if name is not None:
        graphic.name = name
        # Regenerate slug
        slug = generate_slug(name)
        counter = 2
        original_slug = slug
        while await get_graphic_by_slug(db, slug):
            if slug == graphic.slug:
                break
            slug = f"{original_slug}-{counter}"
            counter += 1
        graphic.slug = slug
    
    if description is not None:
        graphic.description = description
    if svg_background is not None:
        graphic.svg_background = svg_background
    if widgets is not None:
        # Serialize widgets to JSON if it's a list/dict
        if isinstance(widgets, str):
            graphic.widgets = widgets
        else:
            graphic.widgets = json.dumps(widgets)
    if is_published is not None:
        graphic.is_published = is_published
    if updated_by is not None:
        graphic.updated_by = updated_by
    
    await db.flush()
    await db.commit()
    await db.refresh(graphic)
    await db.commit()
    return graphic


async def delete_graphic(db: AsyncSession, graphic_id: int) -> bool:
    """Delete a graphic."""
    graphic = await get_graphic_by_id(db, graphic_id)
    if graphic:
        await db.delete(graphic)
        await db.flush()
        await db.commit()
        return True
    return False


async def duplicate_graphic(
    db: AsyncSession,
    graphic_id: int,
    created_by: int,
) -> Optional[Graphic]:
    """Create a copy of an existing graphic."""
    original = await get_graphic_by_id(db, graphic_id)
    if not original:
        return None
    
    return await create_graphic(
        db,
        name=f"{original.name} (copy)",
        created_by=created_by,
        description=original.description,
        svg_background=original.svg_background,
        widgets=original.widgets,
        is_published=False,
    )


async def list_graphics(
    db: AsyncSession,
    published_only: bool = False,
    created_by: int | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[Graphic]:
    """List graphics with optional filters."""
    query = select(Graphic)
    
    if published_only:
        query = query.where(Graphic.is_published == True)
    
    if created_by is not None:
        query = query.where(Graphic.created_by == created_by)
    
    query = query.offset(skip).limit(limit).order_by(Graphic.created_at.desc())
    result = await db.execute(query)
    return result.scalars().all()


async def toggle_published(db: AsyncSession, graphic_id: int) -> Optional[Graphic]:
    """Toggle published state of a graphic."""
    graphic = await get_graphic_by_id(db, graphic_id)
    if graphic:
        graphic.is_published = not graphic.is_published
        await db.flush()
        await db.commit()
        await db.refresh(graphic)
    return graphic
