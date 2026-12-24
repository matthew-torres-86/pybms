from datetime import datetime
from ipaddress import IPv4Address

from BAC0.scripts.Base import DiscoveredDevice
from pydantic import BaseModel, Field

from app.bacnet.models.bacnet_object import BACnetObject, ObjectType
from app.db.models.device import Device


class DeviceInstanceRange(BaseModel):
    start: int = Field(
        default=0,
        ge=0,
        le=4194303,
        description="Start of the device instance range",
    )
    end: int = Field(
        default=4194303,
        ge=0,
        le=4194303,
        description="End of the device instance range",
    )


class BACnetDevice(BACnetObject):
    instance: int
    device_name: str | None = None
    address: IPv4Address
    object_type: ObjectType = ObjectType.DEVICE
    network_number: int | None = None
    vendor_id: int | None = None
    vendor_name: str | None = None
    port: int = 47808
    last_seen: datetime | None = None
    is_online: bool | None = None

    @classmethod
    def from_discovery(cls, discovery: DiscoveredDevice):
        device_object_instance = discovery["object_instance"]
        return cls(
            object_type=ObjectType.DEVICE,
            instance=int(device_object_instance[1]),
            address=IPv4Address(discovery["address"]),
            vendor_id=discovery["vendor_id"] if "vendor_id" in discovery else None,
            vendor_name=(
                discovery["vendor_name"] if "vendor_name" in discovery else None
            ),
        )

    @classmethod
    def from_device(cls, record: Device):
        return cls(
            object_type=ObjectType.DEVICE,
            instance=record.instance,
            address=IPv4Address(record.address),
            vendor_id=record.vendor_id,
            vendor_name=record.vendor_name,
        )
