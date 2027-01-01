"""
CRUD operations for points.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.point import Point


async def insert_point(db: AsyncSession, point: Point, device_id: int) -> Point:
    """Create a new point record in the database."""
    db.add(point)
    await db.commit()
    await db.refresh(point)
    return point


async def get_point_by_id(db: AsyncSession, _id: int) -> Optional[Point]:
    """Get a point by ID."""
    return await db.scalar(select(Point).where(Point.id == _id))


async def get_points_by_point_ids(
    db: AsyncSession, point_ids: list[int]
) -> list[Point]:
    """Get points by their point IDs."""
    result = await db.execute(select(Point).where(Point.id.in_(point_ids)))
    return list(result.scalars().all())


async def list_points(
    db: AsyncSession,
    skip: int = 0,
    limit: int = 100,
) -> List[Point]:
    """List points with optional filters."""
    query = select(Point)

    query = query.offset(skip).limit(limit).order_by(Point.id.desc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def update_point(
    db: AsyncSession,
    id: int,
    name: Optional[str] = None,
    state_text: Optional[dict[int, str]] = None,
    units: Optional[str] = None,
) -> Optional[Point]:
    """Update a point."""
    point = await get_point_by_id(db, id)
    if not point:
        return None

    if name is not None:
        point.name = name

    if state_text is not None:
        point.config["state_text"] = state_text

    if units is not None:
        point.config["units"] = units

    await db.commit()
    await db.refresh(point)
    return point


async def delete_point(db: AsyncSession, _id: int) -> bool:
    """Delete a point."""
    point = await get_point_by_id(db, _id)
    if not point:
        return False

    await db.delete(point)
    await db.commit()
    return True


__all__ = [
    "insert_point",
    "get_point_by_id",
    "list_points",
    # "update_point",
    "delete_point",
]
