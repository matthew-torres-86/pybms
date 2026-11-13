"""
BACnet REST API routes with role-based access control.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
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
    global_broadcast: bool = False,
    device_id_low: Optional[int] = Query(
        None, description="Lowest device ID to discover"
    ),
    device_id_high: Optional[int] = Query(
        None, description="Highest device ID to discover"
    ),
    networks: Optional[str] = Query(
        None, description="Comma-separated network numbers to search (e.g., 0,1,2)"
    ),
):
    """
    Trigger device discovery. Requires admin role.

    Can discover with global broadcast, within a specific device ID range,
    and optionally on specific networks.

    Parameters:
    - global_broadcast: If True, broadcast to entire network (default False for efficiency)
    - device_id_low: Lowest device ID to target (optional, requires device_id_high)
    - device_id_high: Highest device ID to target (optional, requires device_id_low)
    - networks: Comma-separated network numbers to search (e.g., "0,1,2")

    Examples:
    - POST /discover - Search all known networks, full device ID range
    - POST /discover?device_id_low=1000&device_id_high=2000 - Range discovery
    - POST /discover?networks=0,1&device_id_low=100&device_id_high=500 - Targeted discovery
    - POST /discover?global_broadcast=true - Broadcast to entire network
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

    # Parse networks parameter
    network_list = None
    if networks:
        try:
            network_list = [int(n.strip()) for n in networks.split(",")]
            if any(n < 0 or n > 65535 for n in network_list):
                raise ValueError("Network numbers must be between 0 and 65535")
        except ValueError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid networks parameter: {str(e)}",
            )

    try:
        if device_id_low is not None and device_id_high is not None:
            # Range-based discovery
            devices = await bacnet.discover_devices_in_range(
                device_id_low=device_id_low,
                device_id_high=device_id_high,
                networks=network_list,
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


@router.get("/database/devices", response_model=list[DeviceInfo])
async def get_database_devices(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get all devices stored in database (mock devices or discovered devices)."""
    from app.db.models import BACnetDevice
    from sqlalchemy import select
    
    result = await db.execute(select(BACnetDevice))
    db_devices = result.scalars().all()
    
    # Convert to DeviceInfo model
    devices = [
        DeviceInfo(
            db_id=d.id,
            address=d.address,
            device_id=d.device_id,
            name=d.name,
            vendor=d.vendor,
            model=d.model,
            is_online=d.is_online,
            last_seen=d.last_seen,
        )
        for d in db_devices
    ]
    
    return devices


@router.get("/database/devices/{device_id}/points")
async def get_device_points(
    device_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get all points for a specific device."""
    from app.db.models import BACnetDevice, BACnetPoint
    from sqlalchemy import select
    
    # Get device
    result = await db.execute(select(BACnetDevice).where(BACnetDevice.id == device_id))
    device = result.scalar_one_or_none()
    
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    
    # Get points
    result = await db.execute(select(BACnetPoint).where(BACnetPoint.device_id == device_id))
    points = result.scalars().all()
    
    return {
        "device": {
            "id": device.id,
            "address": device.address,
            "device_id": device.device_id,
            "name": device.name,
            "vendor": device.vendor,
            "model": device.model,
            "is_online": device.is_online,
            "last_seen": device.last_seen,
        },
        "points": [
            {
                "id": p.id,
                "name": p.name,
                "address": p.address,
                "obj_type": p.obj_type,
                "instance": p.instance,
                "units": p.units,
                "point_id": p.point_id,
            }
            for p in points
        ]
    }


@router.websocket("/ws/graphics/{graphic_id}")
async def websocket_graphics(websocket: WebSocket, graphic_id: int):
    """WebSocket endpoint for real-time graphics data binding.
    
    Clients subscribe to specific BACnet points and receive updates in real-time.
    
    Message format (from client):
    {
        "type": "subscribe",
        "point_id": "192.168.1.10:analogInput:1"
    }
    
    or
    
    {
        "type": "unsubscribe",
        "point_id": "192.168.1.10:analogInput:1"
    }
    
    Server broadcasts:
    {
        "type": "point_update",
        "point_id": "192.168.1.10:analogInput:1",
        "value": 72.5,
        "timestamp": "2026-11-13T04:45:00.000000"
    }
    """
    from app.websocket import ws_manager
    
    try:
        await ws_manager.connect(websocket, graphic_id)
        
        while True:
            data = await websocket.receive_json()
            
            if data.get("type") == "subscribe":
                point_id = data.get("point_id")
                if point_id:
                    await ws_manager.subscribe_point(websocket, graphic_id, point_id)
                    
                    # Send confirmation
                    await websocket.send_json({
                        "type": "subscribed",
                        "point_id": point_id,
                    })
            
            elif data.get("type") == "unsubscribe":
                point_id = data.get("point_id")
                if point_id:
                    await ws_manager.unsubscribe_point(websocket, graphic_id, point_id)
                    
                    # Send confirmation
                    await websocket.send_json({
                        "type": "unsubscribed",
                        "point_id": point_id,
                    })
            
            elif data.get("type") == "ping":
                # Respond to keep-alive pings
                await websocket.send_json({"type": "pong"})
    
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket, graphic_id)
        logger.info(f"WebSocket disconnected from graphic {graphic_id}")
    except Exception as e:
        logger.error(f"WebSocket error on graphic {graphic_id}: {e}")
        await ws_manager.disconnect(websocket, graphic_id)
