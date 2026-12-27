"""
BACnet point writes, as a mixin for BACnetDriver.

    class BACnetDriver(BACnetWriteMixin, ProtocolDriver):
        ...

and DELETE the old `write_point` stub inside BACnetDriver: a method in the class
body would override this one.

BAC0 takes a write as one string:

    "<address>:<port> <objectType> <instance> presentValue <value> - <priority>"

for example   "10.21.103.50:47808 analogOutput 3 presentValue 55.0 - 8"
and a release  "10.21.103.50:47808 analogOutput 3 presentValue null - 8"

That string is split on spaces, so every piece is checked before it goes in.
Without that, a stray space in an object type could change what gets written.

Only presentValue is ever written, and only on object types that can take a
command. Inputs (analogInput, binaryInput, multiStateInput) never can.

NOTE: BAC0 may log a failed write instead of raising. That is why the service
reads the value back afterwards and reports whether it took effect.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from app.point.writes import BOOLEAN, DEFAULT_PRIORITY, ENUM, NUMERIC, WriteFailed

# Object types that can be commanded, keyed with all punctuation removed and
# lower-cased so "analogOutput" and "analog-output" both match.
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


class BACnetWriteMixin:
    """Expects `self.bacnet` (the BAC0 application, or None when not started)."""

    write_timeout_s = 15.0

    def write_kind(self, point: Any) -> str | None:
        object_type = point.config.get("object_type")
        return write_kind_for(object_type) if isinstance(object_type, str) else None

    async def write_point(
        self,
        device: Any,
        point: Any,
        value: float | bool | int | None,
        priority: int | None = None,
    ) -> None:
        """Write `value` at `priority`; value None releases that priority."""
        kind = self.write_kind(point)
        if kind is None:
            raise WriteFailed("This object cannot be written")
        bacnet = getattr(self, "bacnet", None)
        if bacnet is None:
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
            await asyncio.wait_for(bacnet.write(args), self.write_timeout_s)
        except TimeoutError:
            raise WriteFailed("The device did not answer in time") from None
        except Exception as exc:  # BAC0 raises several distinct types
            raise WriteFailed(f"The device refused the write: {exc}") from exc
