from ipaddress import IPv4Address
from typing import Literal, Optional

from BAC0.scripts.Base import DiscoveredDevice
from pydantic import BaseModel, Field

from app.api.models.device import DEVICE_TYPES, Device
from app.api.models.protocol import DeviceConfig, Protocol
from app.bacnet.models.bacnet_object import ObjectType
from app.db.models.device import Device as DBDevice
from app.device.registry import device_type_registry


class BACnetIPConfig(DeviceConfig):
    instance: int
    address: str | IPv4Address
    port: int = 47808
    vendor_id: Optional[int] = None
    vendor_name: Optional[str] = None
    network_number: Optional[int] = None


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


@device_type_registry.register
class BACnetDevice(Device):
    protocol: Literal[Protocol.BACNETIP] = Protocol.BACNETIP  # type: ignore
    instance: int
    address: IPv4Address
    object_type: ObjectType = ObjectType.DEVICE
    network_number: int | None = None
    vendor_id: int | None = None
    vendor_name: str | None = None
    port: int = 47808

    @property
    def config(self) -> BACnetIPConfig:
        return BACnetIPConfig(
            instance=self.instance,
            address=str(self.address),
            port=self.port,
            vendor_id=self.vendor_id,
            vendor_name=self.vendor_name,
            network_number=self.network_number,
        )

    @classmethod
    def from_discovery(
        cls,
        discovery: DiscoveredDevice,
        name: str | None = None,
    ):
        device_object_instance = discovery["object_instance"]
        return cls(
            name=name or f"Device-{device_object_instance[1]}",
            description=f"Device-{device_object_instance[1]}",
            enabled=True,
            protocol=Protocol.BACNETIP,
            object_type=ObjectType.DEVICE,
            instance=int(device_object_instance[1]),
            address=IPv4Address(discovery["address"]),
            vendor_id=discovery["vendor_id"] if "vendor_id" in discovery else None,
            vendor_name=(
                discovery["vendor_name"] if "vendor_name" in discovery else None
            ),
        )

    @classmethod
    def from_db(cls, db_obj: DBDevice):
        return cls(
            object_type=ObjectType.DEVICE,
            instance=db_obj.config["instance"],
            name=db_obj.name,
            description=db_obj.description,
            enabled=db_obj.enabled,
            protocol=Protocol.BACNETIP,
            address=db_obj.config["address"],
            network_number=db_obj.config["network_number"],
            vendor_id=db_obj.config["vendor_id"],
            vendor_name=db_obj.config["vendor_name"],
            port=db_obj.config["port"],
        )


DEVICE_TYPES[Protocol.BACNETIP] = BACnetDevice
