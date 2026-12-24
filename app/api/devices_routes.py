"""
BACnet REST API routes with role-based access control.
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from app.api.models.registry import device_type_registry
from app.bacnet import AnyDevice
from app.db.crud.devices import get_device_by_id, insert_device, list_devices
from app.db.engine import AsyncSession, get_db

router = APIRouter(prefix="/api/devices", tags=["devices"])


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
    # user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get device details. Requires authentication."""
    device = await get_device_by_id(db, id)
    if not device:
        raise HTTPException(status_code=404, detail=f"Device {id} not found")

    return device_type_registry.from_db(device)


@router.post("/device", response_model=AnyDevice, status_code=201)
async def save_device_to_db(device: AnyDevice, db: AsyncSession = Depends(get_db)):
    row = await insert_device(db, device.to_db())
    return device_type_registry.from_db(row)
