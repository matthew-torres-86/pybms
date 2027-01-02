"""
Where editing meets YOUR BACnet device model. A BACnet device's address, port and network number are
stored inside its config, and only your model class knows how. So they are changed THROUGH it, which also
runs its own validation, and this is the only file that needs to know.

(Name, description and enabled are ordinary columns of the device row, edited directly in routes.py, so
renaming or switching off a device does not depend on anything here.)

What it assumes, all of which the rest of your app already relies on:

  * `BACnetDevice.from_db(row)` builds the model from a database row (the registry calls it).
  * The model has `.address`, `.port`, `.instance` and `.network_number` (the API's BACnetDevice schema).
  * It is a Pydantic v2 model: `.model_dump()` and `.model_validate(...)`.
  * `model.to_db()` gives a database row whose `.config` is what to store. If your class names it
    differently, change apply_connection() below.

Adjust the imports if your modules are named differently.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable, Mapping
from typing import Any

from app.api.models.protocol import Protocol
from app.bacnet.models.bacnet_device import BACnetDevice

MAX_NAME_LENGTH = 128  # devices.name
MAX_DESCRIPTION_LENGTH = 512
MAX_NETWORK = 65534

EDITABLE = ("name", "description", "enabled", "address", "port", "network_number")
CONNECTION = (
    "address",
    "port",
    "network_number",
)  # stored in the device's config, so changed through its model


def _has_control_characters(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def name_problem(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return "Give the device a name."
    name = raw.strip()
    if len(name) > MAX_NAME_LENGTH:
        return f"A name can be at most {MAX_NAME_LENGTH} characters."
    if _has_control_characters(name):
        return "A name cannot contain control characters."
    return None


def clean_address(raw: Any) -> str:
    """A device's IPv4 address, in its standard form. ValueError, in plain words, if it is not one a
    device could be at."""
    problem = "The address must be an IPv4 address such as 10.0.0.5."
    if not isinstance(raw, str):
        raise ValueError(problem)
    try:
        address = ipaddress.IPv4Address(raw.strip())
    except ValueError:
        raise ValueError(problem) from None
    if (
        address.is_unspecified
        or address.is_multicast
        or address == ipaddress.IPv4Address("255.255.255.255")
    ):
        raise ValueError(
            "That is not an address a device can be at (0.0.0.0, a multicast or the broadcast address)."
        )
    return str(address)


def _whole(value: Any, label: str, low: int, high: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not low <= value <= high
    ):
        raise ValueError(f"{label} must be a whole number from {low} to {high}.")
    return value


def clean_edit(fields: Mapping[str, Any]) -> dict[str, Any]:
    """The edit the person asked for, checked and tidied. `fields` holds only what was SENT.
    ValueError in plain words if any of it is not acceptable.

    Name and description are trimmed. An empty description, and a null network number, CLEAR the
    value; everything else must have one."""
    unknown = sorted(set(fields) - set(EDITABLE))
    if unknown:
        raise ValueError(f"These cannot be edited: {', '.join(unknown)}.")
    edit: dict[str, Any] = {}
    for field, value in fields.items():
        if field == "name":
            problem = name_problem(value)
            if problem:
                raise ValueError(problem)
            edit[field] = value.strip()
        elif field == "description":
            text = "" if value is None else value
            if not isinstance(text, str):
                raise ValueError("The description must be text.")
            text = text.strip()
            if len(text) > MAX_DESCRIPTION_LENGTH:
                raise ValueError(
                    f"A description can be at most {MAX_DESCRIPTION_LENGTH} characters."
                )
            if _has_control_characters(text):
                raise ValueError("A description cannot contain control characters.")
            edit[field] = text or None
        elif field == "enabled":
            if not isinstance(value, bool):
                raise ValueError("Enabled must be true or false.")
            edit[field] = value
        elif field == "address":
            edit[field] = clean_address(value)
        elif field == "port":
            edit[field] = _whole(value, "The port", 1, 65535)
        elif field == "network_number":
            edit[field] = (
                None
                if value is None
                else _whole(value, "The network number", 1, MAX_NETWORK)
            )
    return edit


def differences(current: Mapping[str, Any], edit: Mapping[str, Any]) -> dict[str, Any]:
    """Only what would actually change: a field set to the value it already has is not a change."""
    return {
        field: value for field, value in edit.items() if current.get(field) != value
    }


def identity_key(address: Any, port: Any, instance: Any) -> str:
    """Where a device is and which one it is: "10.0.0.5:47808#1234"."""
    return f"{address}:{int(port)}#{int(instance)}"


def name_taken(name: str, other_names: Iterable[str]) -> bool:
    """Is this name used by another device? Names are compared without regard to case."""
    lower = name.lower()
    return any(other.lower() == lower for other in other_names)


def describe_changes(current: Mapping[str, Any], changes: Mapping[str, Any]) -> str:
    """For the log: name: 'A' -> 'B', enabled: True -> False."""

    def short(value: Any) -> str:
        text = repr(value)
        return text if len(text) <= 60 else text[:57] + "..."

    return ", ".join(
        f"{field}: {short(current.get(field))} -> {short(value)}"
        for field, value in changes.items()
    )


PROTOCOL = Protocol.BACNETIP
DEVICE_CLASS = BACnetDevice


def protocol_value() -> str:
    """What is stored in devices.protocol for a BACnet device."""
    return str(getattr(PROTOCOL, "value", PROTOCOL))


def is_bacnet(row: Any) -> bool:
    stored = getattr(row, "protocol", None)
    return str(getattr(stored, "value", stored)) == protocol_value()


def connection_of(row: Any) -> dict[str, Any]:
    """Where a BACnet device is now, read through your model."""
    device = DEVICE_CLASS.from_db(row)
    return {
        "address": str(device.address),
        "port": int(device.port),
        "network_number": device.network_number,
        "instance": int(device.instance),
    }


def identity_of(row: Any) -> str:
    connection = connection_of(row)
    return identity_key(
        connection["address"], connection["port"], connection["instance"]
    )


def apply_connection(row: Any, changes: dict[str, Any]) -> None:
    """Move a BACnet device: set its address, port and/or network number. Goes through your model, so its
    validators run; a ValueError (Pydantic's ValidationError is one) means the change is not acceptable.
    """
    device = BACnetDevice.from_db(row)
    updated = BACnetDevice.model_validate({**device.model_dump(), **changes})
    row.config = updated.to_db()
