"""
BACnet driver: connection, device discovery, operations.

Implements ProtocolDriver, so the poller reads BACnet points through the same
interface as any other protocol. The BAC0-specific helpers (who_is, read,
read_multiple, discover_*) are kept for routes and discovery.

Point config (points.config JSON) expected keys:
    object_type   "analogInput" or "analog-input" (bacpypes3 accepts either)
    instance      object instance number
    property      optional, defaults to "presentValue"

Writes (see write_point): only presentValue is ever written, and only on object
types that can take a command. Inputs (analogInput, binaryInput,
multiStateInput) never can. BAC0 takes a write as one string:

    "<address>:<port> <objectType> <instance> presentValue <value> - <priority>"

for example   "10.21.103.50:47808 analogOutput 3 presentValue 55.0 - 8"
and a release "10.21.103.50:47808 analogOutput 3 presentValue null - 8"

That string is split on spaces, so build_write_args checks every piece first.
BAC0 may log a failed write instead of raising, which is why the write service
reads the value back afterwards and reports whether it took effect.
"""

import asyncio
import re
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
from app.point.writes import BOOLEAN, DEFAULT_PRIORITY, ENUM, NUMERIC, WriteFailed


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


# ---- write helpers ---------------------------------------------------------
# Plain functions, so they can be tested without BAC0 or a network.

# Object types that can be commanded, keyed with all punctuation removed and
# lower-cased, so "analogOutput" and "analog-output" both match.
_COMMANDABLE = {
    "analogoutput": NUMERIC,
    "analogvalue": NUMERIC,
    "binaryoutput": BOOLEAN,
    "binaryvalue": BOOLEAN,
    "multistateoutput": ENUM,
    "multistatevalue": ENUM,
}

_OBJECT_TYPE = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)*")
_ADDRESS = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}")
_VALUE_TEXT = re.compile(r"null|active|inactive|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


def write_kind_for(object_type: str) -> str | None:
    """analog / binary / multistate for an object type that can be written, else None."""
    return _COMMANDABLE.get(re.sub(r"[^a-z]", "", object_type.lower()))


def is_writable(object_type: str) -> bool:
    """True if the object type can be written to."""
    return write_kind_for(object_type) is not None


def bac0_value_text(kind: str, value: Any) -> str:
    """The value as BAC0 wants it written. None means release (relinquish)."""
    if value is None:
        return "null"
    if kind == BOOLEAN:
        return "active" if value else "inactive"
    if kind == ENUM:
        return str(int(value))
    return repr(float(value))


def build_write_args(
    address: Any,
    port: int,
    object_type: str,
    instance: int,
    value_text: str,
    priority: int,
) -> str:
    """The BAC0 command string, or ValueError if any piece looks wrong."""
    address = str(address)
    if not _ADDRESS.fullmatch(address):
        raise ValueError(f"unsupported address {address!r}")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError(f"bad port {port!r}")
    if not isinstance(object_type, str) or not _OBJECT_TYPE.fullmatch(object_type):
        raise ValueError(f"bad object type {object_type!r}")
    if (
        isinstance(instance, bool)
        or not isinstance(instance, int)
        or not 0 <= instance <= 4194302
    ):
        raise ValueError(f"bad instance {instance!r}")
    if not _VALUE_TEXT.fullmatch(value_text):
        raise ValueError(f"bad value {value_text!r}")
    if (
        isinstance(priority, bool)
        or not isinstance(priority, int)
        or not 1 <= priority <= 16
    ):
        raise ValueError(f"bad priority {priority!r}")
    return f"{address}:{port} {object_type} {instance} presentValue {value_text} - {priority}"


class BACnetDriver(ProtocolDriver):
    protocol = Protocol.BACNETIP

    # Seconds to wait for a device to answer a write
    write_timeout_s = 15.0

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

    def write_kind(self, point: PollPoint) -> str | None:
        """analog / binary / multistate if this object can take a command, else None.
        (The database's `writable` flag is checked separately, by the write service.)"""
        object_type = point.config.get("object_type")
        return write_kind_for(object_type) if isinstance(object_type, str) else None

    async def write_point(
        self,
        device: Device,
        point: PollPoint,
        value: float | bool | str | None,
        priority: int | None = None,
    ) -> None:
        """Write `value` at `priority` (default 8). A value of None releases
        (relinquishes) that priority. Raises WriteFailed if the write did not
        happen or was refused."""
        if not isinstance(device, BACnetDevice):
            raise WriteFailed(f"{type(device).__name__} is not a BACnet device")
        kind = self.write_kind(point)
        if kind is None:
            raise WriteFailed("This object cannot be written")
        if self.bacnet is None:
            raise WriteFailed("BACnet is not connected")

        try:
            args = build_write_args(
                device.address,
                device.port,
                point.config["object_type"],
                point.config["instance"],
                bac0_value_text(kind, value),
                DEFAULT_PRIORITY if priority is None else priority,
            )
        except (ValueError, KeyError) as exc:
            raise WriteFailed(
                f"The point's BACnet settings are not valid: {exc}"
            ) from exc

        try:
            await asyncio.wait_for(self.bacnet._write(args), self.write_timeout_s)
        except TimeoutError:
            raise WriteFailed("The device did not answer in time") from None
        except Exception as exc:  # BAC0 raises several distinct types
            raise WriteFailed(f"The device refused the write: {exc}") from exc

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
