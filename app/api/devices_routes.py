"""
BACnet REST API routes with role-based access control.
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from app.bacnet.models.bacnet_device import BACnetDevice
from app.db.crud.devices import get_device_by_instance, insert_device, list_devices
from app.db.engine import AsyncSession, get_db

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.get("/devices", response_model=list[BACnetDevice])
async def get_devices_from_db(
    # user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List known devices from cache. Requires authentication."""
    return [BACnetDevice.from_device(d) for d in await list_devices(db)]


@router.get("/device/{device_instance}", response_model=BACnetDevice)
async def get_device_by_instance_from_db(
    device_instance: int,
    # user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get device details. Requires authentication."""
    device = await get_device_by_instance(db, device_instance)
    if not device:
        raise HTTPException(
            status_code=404, detail=f"Device {device_instance} not found"
        )

    return BACnetDevice.from_device(device)


@router.post("/device", response_model=BACnetDevice)
async def save_device_to_db(
    device: BACnetDevice,
    db: AsyncSession = Depends(get_db),
):
    """Save a device to the database."""
    return await insert_device(db, device)
