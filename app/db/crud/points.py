"""
CRUD operations for points.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bacnet.models.bacnet_point import BACnetPoint
from app.db.models.point import Point


async def insert_point(db: AsyncSession, point: BACnetPoint, device_id: int) -> Point:
    """Create a new point record in the database."""
    record = Point(
        object_type=point.object_type,
        instance=point.instance,
        name=point.name,
        description=point.description,
        units=point.units,
        device_id=device_id,
    )

    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


async def get_point_by_id(db: AsyncSession, _id: int) -> Optional[Point]:
    """Get a point by ID."""
    return await db.scalar(select(Point).where(Point.id == _id))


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


# async def update_device(
#     db: AsyncSession,
#     device_id: int,
#     name: Optional[str] = None,
#     vendor: Optional[str] = None,
#     model: Optional[str] = None,
#     last_seen: Optional[datetime] = None,
#     is_online: Optional[bool] = None,
# ) -> Optional[BACnetDeviceRecord]:
#     """Update a device."""
#     device = await get_device_by_id(db, device_id)
#     if not device:
#         return None

#     if name is not None:
#         device.name = name

#     if vendor is not None:
#         device.vendor = vendor

#     if model is not None:
#         device.model = model

#     if last_seen is not None:
#         device.last_seen = last_seen

#     if is_online is not None:
#         device.is_online = is_online

#     await db.commit()
#     await db.refresh(device)
#     return device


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
