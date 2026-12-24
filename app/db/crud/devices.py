"""
CRUD operations for BACnet devices.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bacnet.models.bacnet_device import BACnetDevice
from app.db.models.device import Device


async def insert_device(db: AsyncSession, device: BACnetDevice) -> Device:
    """Create a new device record in the database."""
    record = Device(
        address=str(device.address),
        instance=device.instance,
        name=f"Device-{device.instance}",
        vendor_name=device.vendor_name,
        vendor_id=device.vendor_id,
        last_seen=device.last_seen,
        is_online=device.is_online,
    )

    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


async def get_device_by_instance(
    db: AsyncSession, device_instance: int
) -> Optional[Device]:
    """Get a device by ID."""
    return await db.scalar(select(Device).where(Device.instance == device_instance))


async def get_device_by_address(db: AsyncSession, address: str) -> Optional[Device]:
    """Get a device by address."""
    return await db.scalar(select(Device).where(Device.address == address))


async def list_devices(
    db: AsyncSession,
    is_online: Optional[bool] = None,
    skip: int = 0,
    limit: int = 100,
) -> List[Device]:
    """List devices with optional filters."""
    query = select(Device)

    if is_online is not None:
        query = query.where(Device.is_online == is_online)

    query = query.offset(skip).limit(limit).order_by(Device.last_seen.desc())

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
    device = await get_device_by_instance(db, device_id)
    if not device:
        return False

    await db.delete(device)
    await db.commit()
    return True


__all__ = [
    "insert_device",
    "get_device_by_instance",
    "get_device_by_address",
    "list_devices",
    # "update_device",
    "delete_device",
]
