"""
BACnet REST API routes with role-based access control.
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)
from starlette.requests import Request

from app.auth import User, get_current_user, require_role
from app.bacnet import BACnetDriver, COVManager
from app.bacnet.driver import is_writable
from app.bacnet.models.bacnet_device import BACnetDevice, DeviceInstanceRange
from app.bacnet.models.bacnet_object import BACnetObject, ObjectType
from app.bacnet.models.bacnet_point import BACnetPoint
from app.db.crud.devices import get_device_by_id
from app.db.engine import AsyncSession, get_db

router = APIRouter(prefix="/api/bacnet", tags=["bacnet"])


# Dependency functions - NOT exposed in OpenAPI docs
async def get_bacnet(request: Request) -> BACnetDriver:
    """Get BACnetManager from app state."""
    return request.app.state.bacnet


async def get_cov(request: Request) -> COVManager:
    """Get COVManager from app state."""
    return request.app.state.cov


@router.get("/discover", response_model=list[BACnetDevice])
async def discover_devices(
    admin: User = Depends(require_role("admin")),
    user: User = Depends(get_current_user),
    global_broadcast: bool = False,
    range_start: int | None = 0,
    range_end: int | None = 4194303,
    networks: str | None = None,
    bacnet: BACnetDriver = Depends(get_bacnet),
) -> list[BACnetDevice]:
    """
    Trigger device discovery. Requires admin role.

    Can discover with global broadcast, within a specific device ID range,
    and optionally on specific networks.

    Parameters:
    - global_broadcast: If True, broadcast to entire network (default False for efficiency)
    - range.start: Lowest device ID to target (optional, requires range.end)
    - range.end: Highest device ID to target (optional, requires range.start)
    - networks: Comma-separated network numbers to search (e.g., "0,1,2")

    Examples:
    - GET /discover - Search all known networks, full device ID range
    - GET /discover?range.start=1000&range.end=2000 - Range discovery
    - GET /discover?networks=0,1&range.start=100&range.end=500 - Targeted discovery
    - GET /discover?global_broadcast=true - Broadcast to entire network
    """
    if not bacnet.is_connected:
        raise HTTPException(status_code=503, detail="BACnet not connected")

    # Parse networks parameter
    network_list = None
    devices = []
    if networks:
        try:
            network_list = [int(n) for n in networks.split(",")]
            if any(n < 0 or n > 65535 for n in network_list):
                raise ValueError("Network numbers must be between 0 and 65535")
        except ValueError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid networks parameter: {str(e)}",
            )

    try:
        if range_start is not None and range_end is not None:
            # Range-based discovery
            devices = await bacnet.discover_devices(
                range=DeviceInstanceRange(start=range_start, end=range_end),
                networks=network_list,
                global_broadcast=global_broadcast,
            )
        else:
            # Global broadcast discovery
            devices = await bacnet.discover_devices(global_broadcast=global_broadcast)

        return devices
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Discovery failed: {str(e)}")


@router.get("/device/{id}/objects")
async def discover_objects_on_a_device(
    id: int,
    user: User = Depends(get_current_user),
    bacnet: BACnetDriver = Depends(get_bacnet),
    db: AsyncSession = Depends(get_db),
) -> list[BACnetObject]:
    """Get objects of a specific device instance. Requires authentication."""
    device = await get_device_by_id(db, id)
    if not device:
        raise HTTPException(status_code=404, detail=f"Device {id} not found")

    try:
        objects = await bacnet.discover_device_objects(BACnetDevice.from_db(device))
        return objects
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get device objects: {str(e)}"
        )


@router.get("/device/{id}/points")
async def discover_points_on_a_device(
    id: int,
    user: User = Depends(get_current_user),
    bacnet: BACnetDriver = Depends(get_bacnet),
    db: AsyncSession = Depends(get_db),
) -> list[BACnetPoint]:
    """Get points of a specific device instance. Requires authentication."""
    device_record = await get_device_by_id(db, id)

    if not device_record:
        raise HTTPException(status_code=404, detail=f"Device {id} not found")
    device = BACnetDevice.from_db(device_record)

    objects = await discover_objects_on_a_device(id, bacnet=bacnet, db=db)
    point_objects = [o for o in objects if o.object_type.is_point()]
    points = []
    for object in point_objects:
        props = await bacnet.read_multiple(
            address=device.address,
            obj_type=object.object_type,
            instance=object.instance,
            props=object.object_type.properties(),
        )
        print(props)
        name = props[0]
        description = props[1]
        present_value = props[2]
        units = str(props[3]) if "units" in object.object_type.properties() else None
        point = BACnetPoint(
            device_id=id,
            type=object.object_type.to_point_type(),
            enabled=True,
            writable=is_writable(object.object_type),
            object_type=object.object_type,
            instance=object.instance,
            name=name,
            description=description,
            present_value=present_value,
            units=units,
        )
        points.append(point)

    # points = [BACnetPoint(**o.__dict__) for o in point_objects]
    return points


@router.get("/device/{id}/object/{object_type}/{object_instance}/present_value")
async def get_object_present_value(
    id: int,
    object_type: ObjectType,
    object_instance: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    bacnet: BACnetDriver = Depends(get_bacnet),
) -> bool | float | int | str | None:
    """Get present value of a specific object of a device instance. Requires authentication."""
    device = await get_device_by_id(db, id)
    if not device:
        raise HTTPException(status_code=404, detail=f"Device {id} not found")

    try:
        points = await bacnet.read(
            address=BACnetDevice.from_db(device).address,
            obj_type=object_type,
            instance=object_instance,
            prop="presentValue",
        )
        return points
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get device points: {str(e)}"
        )
