"""
Pydantic models for BACnet data structures.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class PointSpec(BaseModel):
    """BACnet point specification for addressing."""

    address: str = Field(..., description="BACnet IP address (e.g., '192.168.1.10')")
    obj_type: str = Field(..., description="Object type (e.g., 'analogInput', 'binaryOutput')")
    instance: int = Field(..., description="Object instance number")
    prop: str = Field(default="presentValue", description="Property name to read/write")

    class Config:
        json_schema_extra = {
            "example": {
                "address": "192.168.1.10",
                "obj_type": "analogInput",
                "instance": 1,
                "prop": "presentValue",
            }
        }


class PointValue(BaseModel):
    """Current value of a BACnet point."""

    point_id: str = Field(..., description="Composite key: address:obj_type:instance")
    value: Optional[float | bool | str] = Field(None, description="Current value")
    units: Optional[str] = Field(None, description="Engineering units")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="UTC timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "point_id": "192.168.1.10:analogInput:1",
                "value": 72.5,
                "units": "degF",
                "timestamp": "2026-11-13T02:45:00Z",
            }
        }


class DeviceInfo(BaseModel):
    """BACnet device information."""

    db_id: Optional[int] = Field(None, description="Database primary key")
    address: str = Field(..., description="BACnet IP address")
    device_id: int = Field(..., description="BACnet Device Instance number")
    name: Optional[str] = Field(None, description="Device name")
    vendor: Optional[str] = Field(None, description="Vendor name")
    model: Optional[str] = Field(None, description="Model name")
    is_online: bool = Field(default=False, description="Device online status")
    last_seen: Optional[datetime] = Field(None, description="Last seen timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "address": "192.168.1.10",
                "device_id": 1001,
                "name": "HVAC Controller",
                "vendor": "Johnson Controls",
                "model": "VAV-2000",
                "is_online": True,
                "last_seen": "2026-11-13T02:45:00Z",
            }
        }


class PointInfo(BaseModel):
    """BACnet point metadata."""

    address: str
    obj_type: str
    instance: int
    name: Optional[str] = None
    description: Optional[str] = None
    units: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "address": "192.168.1.10",
                "obj_type": "analogInput",
                "instance": 1,
                "name": "Room Temp Sensor",
                "description": "Temperature setpoint feedback",
                "units": "degF",
            }
        }


class BACnetStatus(BaseModel):
    """BACnet network status."""

    connected: bool = Field(..., description="BACnet manager is connected")
    device_count: int = Field(default=0, description="Number of discovered devices")
    online_device_count: int = Field(default=0, description="Number of online devices")
    point_count: int = Field(default=0, description="Total points in registry")
    cov_subscription_count: int = Field(default=0, description="Active COV subscriptions")
    last_discovery: Optional[datetime] = Field(None, description="Last discovery timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "connected": True,
                "device_count": 5,
                "online_device_count": 4,
                "point_count": 127,
                "cov_subscription_count": 12,
                "last_discovery": "2026-11-13T02:45:00Z",
            }
        }
