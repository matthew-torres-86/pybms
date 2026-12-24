"""
Device type registry.

Protocol modules register their concrete Device class here. Once every module
has registered, the registry is frozen and produces the Annotated discriminated
union that routes use as a request/response type.

Why freeze: FastAPI builds its validators when a route is declared (import
time), so a type registered after that point would be silently missing. Freezing
turns that mistake into an immediate, readable error.

Usage in a protocol module:

    @device_registry.register
    class BACnetDevice(Device):
        protocol: Literal[Protocol.BACNETIP] = Protocol.BACNETIP
        ...
"""

from __future__ import annotations

from typing import Annotated, Any, TypeVar, Union

from pydantic import Field

from app.api.models.device import Device
from app.api.models.protocol import Protocol
from app.db.models.device import Device as DBDevice

T = TypeVar("T", bound=Device)


class RegistryError(RuntimeError):
    pass


class DeviceTypeRegistry:
    def __init__(self) -> None:
        self._types: dict[Protocol, type[Device]] = {}
        self._frozen = False
        self._annotation: Any = None

    # ---- registration ------------------------------------------------------

    def register(self, cls: type[T]) -> type[T]:
        """Class decorator. The class must declare a Literal `protocol` default."""
        if self._frozen:
            raise RegistryError(
                f"Cannot register {cls.__name__}: the registry is frozen. Import "
                "protocol modules from app.protocols so they register before "
                "any routes are built."
            )
        field = cls.model_fields.get("protocol")
        protocol = getattr(field, "default", None)
        if not isinstance(protocol, Protocol):
            raise RegistryError(
                f"{cls.__name__} must declare "
                "`protocol: Literal[Protocol.X] = Protocol.X`"
            )
        existing = self._types.get(protocol)
        if existing is not None and existing is not cls:
            raise RegistryError(
                f"{protocol} is already registered to {existing.__name__}"
            )
        self._types[protocol] = cls
        return cls

    def freeze(self) -> None:
        if not self._types:
            raise RegistryError("No device types registered; nothing to freeze")
        self._frozen = True

    # ---- lookup ------------------------------------------------------------

    @property
    def types(self) -> dict[Protocol, type[Device]]:
        return dict(self._types)

    def get(self, protocol: Protocol) -> type[Device]:
        try:
            return self._types[protocol]
        except KeyError:
            raise RegistryError(f"No device type registered for {protocol}") from None

    def from_db(self, row: DBDevice) -> Device:
        """Turn a database row into the right concrete Device subclass."""
        try:
            cls = self._types[Protocol(row.protocol)]
        except (ValueError, KeyError):
            raise RegistryError(
                f"No device type registered for stored protocol {row.protocol!r}"
            ) from None
        return cls.from_db(row)

    # ---- the type routes use -------------------------------------------------

    def annotation(self) -> Any:
        """
        One registered type -> that class itself (Pydantic rejects a
        discriminator on a single-member union). Several -> a discriminated
        union keyed on `protocol`.
        """
        if not self._frozen:
            raise RegistryError("freeze() the registry before building the annotation")
        if self._annotation is None:
            types = tuple(self._types.values())
            self._annotation = (
                types[0]
                if len(types) == 1
                else Annotated[Union[types], Field(discriminator="protocol")]
            )
        return self._annotation


device_type_registry = DeviceTypeRegistry()
