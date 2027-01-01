"""
BACnet REST API routes with role-based access control.
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from app.auth import User, get_current_user
from app.db.crud.devices import get_device_by_id, insert_device, list_devices
from app.db.engine import AsyncSession, get_db
from app.device.protocols import AnyDevice
from app.device.registry import device_type_registry

router = APIRouter(prefix="/api", tags=["devices"])


@router.get("/devices", response_model=list[AnyDevice])
async def get_devices_from_db(
    # user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List devices stored in the database."""
    return [device_type_registry.from_db(d) for d in await list_devices(db)]


@router.get("/device/{id}", response_model=AnyDevice)
async def get_device_by_instance_from_db(
    id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get device details. Requires authentication."""
    device = await get_device_by_id(db, id)
    if not device:
        raise HTTPException(status_code=404, detail=f"Device {id} not found")

    return device_type_registry.from_db(device)


@router.post("/device", response_model=AnyDevice, status_code=201)
async def save_device_to_db(
    device: AnyDevice,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = await insert_device(db, device.to_db())
    return device_type_registry.from_db(row)


@router.post("/devices", response_model=list[AnyDevice], status_code=201)
async def save_devices_to_db(
    devices: list[AnyDevice],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = [await insert_device(db, device.to_db()) for device in devices]
    return [device_type_registry.from_db(row) for row in rows]
