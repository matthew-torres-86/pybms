"""
BACnet driver: connection, device discovery, operations.
"""

import asyncio
from ipaddress import IPv4Address, IPv4Interface
from typing import Optional

import BAC0

from app.bacnet.models.bacnet_device import BACnetDevice, DeviceInstanceRange
from app.bacnet.models.bacnet_object import BACnetObject, ObjectType


class BACnetDriver:
    def __init__(
        self,
        ip: Optional[IPv4Interface] = None,  # e.g. IPv4Interface("10.229.x.y/24")
        bbmd_address: Optional[IPv4Address] = None,
        bbmd_ttl: int = 900,
        port: int = 47808,
    ):
        self.ip = ip
        self.bbmd_address = bbmd_address
        self.bbmd_ttl = bbmd_ttl
        self.port = port
        self.bacnet: Optional[BAC0.lite] = None
        self.devices: list[BACnetDevice] = []
        self.is_connected = False

    async def start(self):
        kwargs = {}
        kwargs["port"] = self.port
        if self.ip is not None:
            # BAC0 wants "address/mask" and optionally the port
            kwargs["ip"] = f"{self.ip.ip}/{self.ip.network.prefixlen}:{self.port}"
        if self.bbmd_address is not None:
            kwargs["bbmdAddress"] = f"{self.bbmd_address}:{self.port}"
            kwargs["bbmdTTL"] = self.bbmd_ttl

        self.bacnet = BAC0.start(**kwargs)
        self.is_connected = True
        return self

    async def stop(self):
        if self.bacnet is not None:
            self.bacnet.disconnect()
            self.bacnet = None
            self.is_connected = False

    async def __aenter__(self):
        return await self.start()

    async def __aexit__(self, *exc):
        await self.stop()

    async def who_is(self, ip_address: IPv4Address, port: int = 47808):
        if self.bacnet is None:
            raise RuntimeError("BACnet manager is not started.")
        return await self.bacnet.who_is(address=f"{ip_address}:{port}")

    async def read(
        self,
        address: IPv4Address,
        obj_type: str,
        instance: int,
        prop: str = "presentValue",
    ):
        if self.bacnet is None:
            raise RuntimeError("BACnet manager is not started.")
        return await self.bacnet.read(
            f"{address}:{self.port} {obj_type} {instance} {prop}"
        )

    async def read_multiple(
        self,
        address: IPv4Address,
        obj_type: str,
        instance: int,
        props: list[str] = ["all"],
    ):
        if self.bacnet is None:
            raise RuntimeError("BACnet manager is not started.")
        return await self.bacnet.readMultiple(
            f"{address}:{self.port} {obj_type} {instance} {' '.join(props)}"
        )

    async def discover_devices(
        self,
        global_broadcast: bool = False,
        range: DeviceInstanceRange = DeviceInstanceRange(),
        networks: Optional[list[int]] = None,
    ):
        if self.bacnet is None:
            raise RuntimeError("BACnet manager is not started.")
        await self.bacnet._discover(
            limits=(range.start, range.end),
            networks=networks or "known",
            global_broadcast=global_broadcast,
        )
        if self.bacnet.discoveredDevices:
            for device in self.bacnet.discoveredDevices.values():
                props = await self.read_multiple(
                    address=IPv4Address(device["address"]),
                    obj_type="device",
                    instance=int(device["object_instance"][1]),
                    props=ObjectType.DEVICE.properties(),
                )
                name = props[0]
                self.devices.append(BACnetDevice.from_discovery(device, name))

        return self.devices

    async def discover_device_objects(
        self,
        device: BACnetDevice,
    ) -> list[BACnetObject]:
        if self.bacnet is None:
            raise RuntimeError("BACnet manager is not started.")
        objects = await self.bacnet.read(
            f"{device.address}:{device.port} device {device.instance} objectList"
        )
        return [
            BACnetObject(instance=obj_instance, object_type=ObjectType(str(obj_type)))
            for obj_type, obj_instance in objects
        ]


async def main():
    async with BACnetDriver() as driver:
        discovered_devices = await driver.discover_devices(global_broadcast=True)
        for device in discovered_devices:
            object_list = await driver.discover_device_objects(device)
            print(object_list)


if __name__ == "__main__":
    asyncio.run(main())
