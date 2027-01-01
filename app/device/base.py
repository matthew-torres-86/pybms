"""
Abstract protocol layer.

A ProtocolDriver owns ONE connection/transport for a protocol (the BAC0 stack,
an MQTT client, a Modbus pool) and serves MANY devices of that protocol.

Drivers receive:
  * the app's own Device subclass (e.g. BACnetDevice), built by the device registry
  * PollPoint objects: a plain snapshot of a points row. `config` is the
    protocol-specific JSON the driver knows how to interpret.

Neither is an ORM object, so drivers never touch a session or lazy-load anything.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, ClassVar

from app.api.models.device import Device
from app.api.models.protocol import Protocol
from config import get_logger

logger = get_logger(__name__)

QUALITY_GOOD = 0
QUALITY_BAD = 1


@dataclass(slots=True, frozen=True)
class PollPoint:
    id: int  # points.id
    config: dict[str, Any]
    updated_at: datetime


@dataclass(slots=True)
class PointValue:
    id: int
    value: float | bool | str | None
    status: str | None = "OK"
    error: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class DriverUnavailable(RuntimeError):
    """No driver registered for this protocol."""


class NotWritable(RuntimeError):
    """The driver does not support writes."""


class ProtocolDriver(ABC):
    protocol: ClassVar[Protocol]

    @abstractmethod
    async def start(self) -> None: ...

    @abstractmethod
    async def stop(self) -> None: ...

    @property
    @abstractmethod
    def is_connected(self) -> bool: ...

    @abstractmethod
    async def read_points(
        self, device: Device, points: Sequence[PollPoint]
    ) -> list[PointValue]:
        """
        Read every point. Must not raise for a single bad point: return a
        PointValue with quality=QUALITY_BAD and an error message instead, so
        one dead object does not blank a whole device.
        """

    async def write_point(
        self,
        device: Device,
        point: PollPoint,
        value: float | bool | str | None,
        priority: int | None = None,
    ) -> None:
        raise NotWritable(f"{self.protocol} driver does not support writes")

    def write_kind(self, point: PollPoint) -> str | None:
        """analog / binary / multistate if this object can take a command, else None.
        (The database's `writable` flag is checked separately, by the write service.)"""
        object_type = point.config.get("object_type")
        return object_type


class DriverManager:
    def __init__(self) -> None:
        self._drivers: dict[Protocol, ProtocolDriver] = {}

    def add(self, driver: ProtocolDriver) -> None:
        self._drivers[driver.protocol] = driver

    def get(self, protocol: Protocol) -> ProtocolDriver:
        driver = self._drivers.get(protocol)
        if driver is None:
            raise DriverUnavailable(f"No driver registered for {protocol}")
        return driver

    async def start_all(self) -> None:
        # One failing protocol must not stop the others from starting.
        drivers = list(self._drivers.values())
        results = await asyncio.gather(
            *(d.start() for d in drivers), return_exceptions=True
        )
        for driver, result in zip(drivers, results):
            if isinstance(result, Exception):
                logger.error("Driver %s failed to start: %s", driver.protocol, result)

    async def stop_all(self) -> None:
        await asyncio.gather(
            *(d.stop() for d in self._drivers.values()), return_exceptions=True
        )

    async def read(
        self, device: Device, points: Sequence[PollPoint]
    ) -> list[PointValue]:
        driver = self.get(device.protocol)
        if not driver.is_connected:
            return [
                PointValue(
                    p.id,
                    None,
                    "FAULT",
                    f"{device.protocol} driver not connected",
                )
                for p in points
            ]
        return await driver.read_points(device, points)
