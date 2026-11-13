"""
BACnet REST API routes with role-based access control.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.bacnet import BACnetManager, COVManager
from app.bacnet.models import BACnetStatus, DeviceInfo, PointSpec, PointValue
from app.db.engine import get_db
from app.db.crud import query_history
from app.db.models import User
from app.auth.dependencies import get_current_user, require_role

router = APIRouter(prefix="/api/bacnet", tags=["bacnet"])


# Request body models
class PointWriteRequest(BaseModel):
    """Request body for writing a BACnet point."""
    spec: PointSpec
    value: float | bool | str
    priority: int = 10  # Default to 10, range 1-16


# Dependency functions - NOT exposed in OpenAPI docs
async def get_bacnet(request: Request) -> BACnetManager:
    """Get BACnetManager from app state."""
    return request.app.state.bacnet


async def get_cov(request: Request) -> COVManager:
    """Get COVManager from app state."""
    return request.app.state.cov


@router.get("/status", response_model=BACnetStatus)
async def get_bacnet_status(
    user: User = Depends(get_current_user),
    bacnet: BACnetManager = Depends(get_bacnet),
    cov: COVManager = Depends(get_cov),
):
    """Get BACnet network status. Requires authentication."""
    return BACnetStatus(
        connected=bacnet.is_connected,
        device_count=len(bacnet.devices),
        online_device_count=sum(1 for d in bacnet.devices.values() if d.is_online),
        point_count=len(bacnet.points),
        cov_subscription_count=cov.subscription_count,
        last_discovery=bacnet.last_discovery,
    )


@router.post("/discover", response_model=list[DeviceInfo])
async def discover_devices(
    admin: User = Depends(require_role("admin")),
    bacnet: BACnetManager = Depends(get_bacnet),
    global_broadcast: bool = True,
    device_id_low: Optional[int] = Query(
        None, description="Lowest device ID to discover"
    ),
    device_id_high: Optional[int] = Query(
        None, description="Highest device ID to discover"
    ),
):
    """
    Trigger device discovery. Requires admin role.

    Can discover with global broadcast or within a specific device ID range.

    Parameters:
    - global_broadcast: If True, broadcast to entire network (default)
    - device_id_low: Lowest device ID to target (optional, requires device_id_high)
    - device_id_high: Highest device ID to target (optional, requires device_id_low)

    Examples:
    - POST /discover - Global broadcast discovery
    - POST /discover?device_id_low=1000&device_id_high=2000 - Range discovery
    """
    if not bacnet.is_connected:
        raise HTTPException(status_code=503, detail="BACnet not connected")

    # Validate device ID range if provided
    if (device_id_low is not None) != (device_id_high is not None):
        raise HTTPException(
            status_code=400,
            detail="Both device_id_low and device_id_high must be specified together",
        )

    if device_id_low is not None and device_id_high is not None:
        if device_id_low < 0 or device_id_high > 4194303:  # BACnet device ID range: 0-4194303
            raise HTTPException(
                status_code=400,
                detail="Device ID must be between 0 and 4194303",
            )
        if device_id_low > device_id_high:
            raise HTTPException(
                status_code=400,
                detail="device_id_low must be less than or equal to device_id_high",
            )

    try:
        if device_id_low is not None and device_id_high is not None:
            # Range-based discovery
            devices = await bacnet.discover_devices_in_range(
                device_id_low=device_id_low,
                device_id_high=device_id_high,
            )
        else:
            # Global broadcast discovery
            devices = await bacnet.discover_devices(global_broadcast=global_broadcast)

        return devices
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Discovery failed: {str(e)}")


@router.get("/devices", response_model=list[DeviceInfo])
async def list_devices(
    user: User = Depends(get_current_user),
    bacnet: BACnetManager = Depends(get_bacnet),
):
    """List known devices from cache. Requires authentication."""
    return list(bacnet.devices.values())


@router.get("/devices/{address}", response_model=DeviceInfo)
async def get_device(
    address: str,
    user: User = Depends(get_current_user),
    bacnet: BACnetManager = Depends(get_bacnet),
):
    """Get device details. Requires authentication."""
    device = bacnet.devices.get(address)
    if not device:
        raise HTTPException(status_code=404, detail=f"Device {address} not found")

    return device


@router.post("/points/read", response_model=PointValue)
async def read_point(
    spec: PointSpec,
    user: User = Depends(get_current_user),
    bacnet: BACnetManager = Depends(get_bacnet),
):
    """Read a single BACnet point. Requires authentication."""
    if not bacnet.is_connected:
        raise HTTPException(status_code=503, detail="BACnet not connected")

    try:
        value = await bacnet.read_point(
            spec.address,
            spec.obj_type,
            spec.instance,
            spec.prop,
        )

        point_id = f"{spec.address}:{spec.obj_type}:{spec.instance}"
        return PointValue(
            point_id=point_id,
            value=value,
            timestamp=datetime.utcnow(),
        )

    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to read point: {str(e)}",
        )


@router.post("/points/read-bulk", response_model=list[PointValue])
async def read_points_bulk(
    specs: list[PointSpec],
    user: User = Depends(get_current_user),
    bacnet: BACnetManager = Depends(get_bacnet),
):
    """Read multiple points efficiently. Requires authentication."""
    if not bacnet.is_connected:
        raise HTTPException(status_code=503, detail="BACnet not connected")

    try:
        results = []
        for spec in specs:
            value = await bacnet.read_point(
                spec.address,
                spec.obj_type,
                spec.instance,
                spec.prop,
            )
            point_id = f"{spec.address}:{spec.obj_type}:{spec.instance}"
            results.append(
                PointValue(
                    point_id=point_id,
                    value=value,
                    timestamp=datetime.utcnow(),
                )
            )
        return results

    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=f"Bulk read failed: {str(e)}",
        )


@router.post("/points/write", response_model=dict)
async def write_point(
    req: PointWriteRequest,
    operator: User = Depends(require_role("operator")),
    bacnet: BACnetManager = Depends(get_bacnet),
):
    """Write to a BACnet point. Requires operator role."""
    if not bacnet.is_connected:
        raise HTTPException(status_code=503, detail="BACnet not connected")

    # Validate priority
    if not (1 <= req.priority <= 16):
        raise HTTPException(
            status_code=400,
            detail="Priority must be between 1 and 16",
        )

    try:
        success = await bacnet.write_point(
            req.spec.address,
            req.spec.obj_type,
            req.spec.instance,
            req.value,
            req.priority,
        )

        if not success:
            raise HTTPException(status_code=502, detail="Write failed (NACK)")

        point_id = f"{req.spec.address}:{req.spec.obj_type}:{req.spec.instance}"
        return {
            "status": "ok",
            "point_id": point_id,
            "value": req.value,
            "priority": req.priority,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=f"Write failed: {str(e)}",
        )


@router.get("/points/{point_id}/history", response_model=list[PointValue])
async def get_point_history(
    point_id: str,
    user: User = Depends(get_current_user),
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    """Get point history with optional date range. Requires authentication."""
    try:
        records = await query_history(db, point_id, start=start, end=end, limit=limit)

        return [
            PointValue(
                point_id=point_id,
                value=r.value_numeric or r.value_text,
                timestamp=r.timestamp,
            )
            for r in records
        ]

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"History query failed: {str(e)}")
