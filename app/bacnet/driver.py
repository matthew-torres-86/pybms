"""
BACnet driver: connection, device discovery, operations.

Implements ProtocolDriver, so the poller reads BACnet points through the same
interface as any other protocol. The BAC0-specific helpers (who_is, read,
read_multiple, discover_*) are kept for routes and discovery.

Point config (points.config JSON) expected keys:
    object_type   "analogInput" or "analog-input" (bacpypes3 accepts either)
    instance      object instance number
    property      optional, defaults to "presentValue"
"""

import asyncio
from collections.abc import Sequence
from ipaddress import IPv4Address, IPv4Interface
from typing import Any, Optional

import BAC0
from BAC0.core.io.IOExceptions import NoResponseFromController
from pydantic import BaseModel, Field, ValidationError

from app.api.models.device import Device
from app.api.models.protocol import Protocol
from app.bacnet.models.bacnet_device import BACnetDevice, DeviceInstanceRange
from app.bacnet.models.bacnet_object import BACnetObject, ObjectType
from app.device.base import PointValue, PollPoint, ProtocolDriver


class _PointRef(BaseModel):
    object_type: str
    instance: int = Field(ge=0, le=4194302)
    property: str = "presentValue"


def _coerce(raw: Any) -> float | bool | str:
    """BAC0 returns bacpypes3 types (Real, BinaryPV, ...). Make them plain."""
    if isinstance(raw, (bool, int, float)):
        return raw
    text = str(raw).strip().lower()
    if text in ("active", "inactive"):
        return text == "active"
    try:
        return float(raw)
    except (TypeError, ValueError):
        return str(raw)


class BACnetDriver(ProtocolDriver):
    protocol = Protocol.BACNETIP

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
        self.port = port  # LOCAL port BAC0 binds to
        self.bacnet: Optional[BAC0.lite] = None
        self.devices: list[BACnetDevice] = []

    # ---- ProtocolDriver ------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        return self.bacnet is not None

    async def start(self) -> None:
        kwargs = {}
        kwargs["port"] = self.port
        if self.ip is not None:
            # BAC0 wants "address/mask" and optionally the port
            kwargs["ip"] = f"{self.ip.ip}/{self.ip.network.prefixlen}:{self.port}"
        if self.bbmd_address is not None:
            kwargs["bbmdAddress"] = f"{self.bbmd_address}:{self.port}"
            kwargs["bbmdTTL"] = self.bbmd_ttl

        self.bacnet = BAC0.start(**kwargs)

    async def stop(self) -> None:
        if self.bacnet is not None:
            self.bacnet.disconnect()
            self.bacnet = None

    async def read_points(
        self, device: Device, points: Sequence[PollPoint]
    ) -> list[PointValue]:
        if not isinstance(device, BACnetDevice):
            raise TypeError(f"{device.name!r} is not a BACnetDevice")

        results: list[PointValue] = []
        # Sequential on purpose: BAC0's first read to a device does a Who-Is and
        # fills a shared cache. Move to read_multiple once the basics are proven.
        for i, point in enumerate(points):
            try:
                ref = _PointRef.model_validate(point.config)
            except ValidationError as exc:
                results.append(
                    PointValue(
                        point.id,
                        None,
                        "FAULT",
                        f"invalid point config: {exc.error_count()} error(s)",
                    )
                )
                continue

            try:
                raw = await self.read(
                    device.address,
                    ref.object_type,
                    ref.instance,
                    ref.property,
                    port=device.port,
                )
            except NoResponseFromController as exc:
                # Device is unreachable. Each further read would burn ~6 s of
                # BAC0 retries, so fail the rest of its points immediately.
                message = str(exc) or "no response from device"
                results.extend(
                    PointValue(p.id, None, "FAULT", message) for p in points[i:]
                )
                break
            except Exception as exc:  # BAC0 raises several distinct types
                results.append(PointValue(point.id, None, "FAULT", str(exc)))
                continue

            if raw is None:
                # BAC0 logs and returns None for a remote unknown-object error
                results.append(
                    PointValue(point.id, None, "FAULT", "no value (unknown object?)")
                )
            else:
                results.append(PointValue(point.id, _coerce(raw)))
        return results

    async def write_point(
        self,
        device: Device,
        point: PollPoint,
        value: float | bool | str,
        priority: int | None = None,
    ) -> None:
        raise NotImplementedError(
            "Writes need the audit trail (PointWrite) and priority-array handling first"
        )

    # ---- lifecycle helpers ---------------------------------------------------

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *exc):
        await self.stop()

    # ---- BAC0 operations -----------------------------------------------------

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
        port: int | None = None,  # the DEVICE's port; defaults to our own
    ):
        if self.bacnet is None:
            raise RuntimeError("BACnet manager is not started.")
        return await self.bacnet.read(
            f"{address}:{port or self.port} {obj_type} {instance} {prop}"
        )

    async def read_multiple(
        self,
        address: IPv4Address,
        obj_type: str,
        instance: int,
        props: list[str] = ["all"],
        port: int | None = None,
    ):
        if self.bacnet is None:
            raise RuntimeError("BACnet manager is not started.")
        return await self.bacnet.readMultiple(
            f"{address}:{port or self.port} {obj_type} {instance} {' '.join(props)}"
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
        self.devices = []  # rebuild each time so repeated discovery does not duplicate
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
