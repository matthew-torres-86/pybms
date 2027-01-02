"""
BACnet REST API routes with role-based access control.
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.models.device import DeviceEdit
from app.auth import User, get_current_user
from app.auth.dependencies import require_admin
from app.db.crud.devices import get_device_by_id, insert_device, list_devices
from app.db.engine import AsyncSession, get_db
from app.db.models.device import Device as DBDevice
from app.device.edit import (
    CONNECTION,
    apply_connection,
    clean_edit,
    connection_of,
    describe_changes,
    differences,
    identity_key,
    identity_of,
    is_bacnet,
    name_taken,
    protocol_value,
)
from app.device.protocols import AnyDevice
from app.device.registry import device_type_registry
from config.logging_config import get_logger

logger = get_logger(__name__)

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


@router.patch("/devices/{device_id}")
async def edit_device(
    device_id: int,
    data: DeviceEdit,
    user=Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(DBDevice, device_id)
    if row is None:
        raise HTTPException(
            status_code=404, detail=f"Device {device_id} does not exist"
        )

    try:
        edit = clean_edit(data.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not edit:
        raise HTTPException(status_code=422, detail="Nothing to change.")

    wants_connection = any(field in edit for field in CONNECTION)
    if wants_connection and not is_bacnet(row):
        raise HTTPException(
            status_code=422,
            detail="The address, port and network number can only be changed for a BACnet device.",
        )

    current = {
        "name": row.name,
        "description": row.description or None,
        "enabled": bool(row.enabled),
    }
    if wants_connection:
        try:
            connection = connection_of(row)
        except Exception:
            logger.exception("Could not read device %s through its model", device_id)
            raise HTTPException(
                status_code=500,
                detail="This device's stored settings could not be read, so its address cannot be changed.",
            )
        current.update(connection)
    changes = differences(current, edit)
    if not changes:  # everything sent is what it already is
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "enabled": bool(row.enabled),
            "changed": [],
        }

    # a name is unique; so is a place (address, port and number)
    if "name" in changes:
        others = (
            await db.scalars(select(DBDevice.name).where(DBDevice.id != row.id))
        ).all()
        if name_taken(changes["name"], others):
            raise HTTPException(
                status_code=409,
                detail=f"A device named “{changes['name']}” already exists.",
            )
    moving = {field: changes[field] for field in CONNECTION if field in changes}
    if "address" in moving or "port" in moving:
        new_place = identity_key(
            moving.get("address", current["address"]),
            moving.get("port", current["port"]),
            current["instance"],
        )
        for other in (
            await db.scalars(
                select(DBDevice).where(
                    DBDevice.protocol == protocol_value(), DBDevice.id != row.id
                )
            )
        ).all():
            try:
                if identity_of(other) == new_place:
                    raise HTTPException(
                        status_code=409,
                        detail=f"“{other.name}” is already at that address, with the same device number.",
                    )
            except HTTPException:
                raise
            except Exception:  # a device that cannot be read cannot be in the way
                logger.warning(
                    "Could not read device %r (id %s) to compare addresses",
                    other.name,
                    other.id,
                )

    if "name" in changes:
        row.name = changes["name"]
    if "description" in changes:
        row.description = changes["description"]
    if "enabled" in changes:
        row.enabled = changes["enabled"]
    if moving:
        try:
            apply_connection(row, moving)
        except ValueError as exc:  # your model's own validation, Pydantic's included
            await db.rollback()
            raise HTTPException(status_code=422, detail=str(exc))
        except Exception:
            await db.rollback()
            logger.exception(
                "Could not apply a connection change to device %s", device_id
            )
            raise HTTPException(
                status_code=500,
                detail="The connection settings could not be changed. See the server log.",
            )

    try:
        await db.commit()
    except IntegrityError:  # two edits at once: the unique name decided
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="That name was taken a moment ago. Choose another."
        )

    logger.warning(
        "DEVICE EDIT by=%s id=%s %s",
        user.username,
        row.id,
        describe_changes(current, changes),
    )
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "enabled": bool(row.enabled),
        "changed": sorted(changes),
    }
