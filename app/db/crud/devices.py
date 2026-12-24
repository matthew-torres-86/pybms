"""
CRUD operations for devices.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.device import Device


async def insert_device(db: AsyncSession, device: Device) -> Device:
    """Create a new device record in the database."""

    db.add(device)
    await db.commit()
    await db.refresh(device)
    return device


async def get_device_by_id(db: AsyncSession, device_id: int) -> Optional[Device]:
    """Get a device by ID."""
    return await db.scalar(select(Device).where(Device.id == device_id))


async def list_devices(
    db: AsyncSession,
) -> List[Device]:
    """List devices with optional filters."""
    query = select(Device)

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


async def delete_device(db: AsyncSession, device_id: int) -> bool:
    """Delete a device."""
    device = await get_device_by_id(db, device_id)
    if not device:
        return False

    await db.delete(device)
    await db.commit()
    return True


__all__ = [
    "insert_device",
    "get_device_by_id",
    "list_devices",
    # "update_device",
    "delete_device",
]
