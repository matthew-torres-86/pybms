"""
The write workflow. The browser sends a point ID and a value, nothing else:
which device, which object and which address come from the database.

  load_target   point -> device -> driver
  menu          what may this user do with this point?
  write         check, send through the driver, read back, record

A point can be written only if ALL of these hold:
  * the point is enabled and flagged `writable` in the database
  * its driver says the object itself accepts commands (inputs never do)
  * the value suits the point's kind, and the priority is 8 to 16
  * the caller has a role that may write (checked in routes.py)
"""

from __future__ import annotations

import math
from typing import Any


from config import get_logger

logger = get_logger(__name__)

NUMERIC = "NUMERIC"
BOOLEAN = "BOOLEAN"
ENUM = "ENUM"

DEFAULT_PRIORITY = 8  # "manual operator"
OPERATOR_PRIORITIES = range(8, 17)  # 8 ... 16

_TRUE_WORDS = {"true", "on", "active", "yes", "1"}
_FALSE_WORDS = {"false", "off", "inactive", "no", "0"}


class InvalidWrite(Exception):
    """The value or priority is not acceptable for this point."""

    pass


class NotFound(Exception):
    """The point or its device does not exist."""

    pass


class NotAllowed(Exception):
    """This point (or this user) may not be written. The message is safe to show."""

    pass


class WriteFailed(RuntimeError):
    """The write was attempted and did not succeed: device error, timeout, not connected."""

    pass


def check_priority(priority: Any) -> int:
    if priority is None:
        return DEFAULT_PRIORITY
    if (
        isinstance(priority, bool)
        or not isinstance(priority, int)
        or priority not in OPERATOR_PRIORITIES
    ):
        raise InvalidWrite(
            f"Priority must be a whole number from {OPERATOR_PRIORITIES[0]} "
            f"to {OPERATOR_PRIORITIES[-1]}"
        )
    return priority


def as_number(raw: Any) -> float | None:
    """A finite number, or None. Booleans are not numbers. Numeric text is accepted."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        number = float(raw)
    elif isinstance(raw, str):
        try:
            number = float(raw.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def as_flag(raw: Any) -> bool | None:
    """True or False for anything that clearly means on or off, otherwise None."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return {1: True, 0: False}.get(int(raw)) if not math.isnan(raw) else None
    if isinstance(raw, str):
        word = raw.strip().lower()
        if word in _TRUE_WORDS:
            return True
        if word in _FALSE_WORDS:
            return False
    return None


def coerce_value(
    kind: str,
    raw: Any,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float | bool | int:
    """The value to send, or InvalidWrite saying what is wrong."""
    if kind == NUMERIC:
        number = as_number(raw)
        if number is None:
            raise InvalidWrite("Enter a number")
        if minimum is not None and number < minimum:
            raise InvalidWrite(f"The value must be at least {minimum:g}")
        if maximum is not None and number > maximum:
            raise InvalidWrite(f"The value must be at most {maximum:g}")
        return number

    if kind == BOOLEAN:
        flag = as_flag(raw)
        if flag is None:
            raise InvalidWrite("Choose On or Off")
        return flag

    if kind == ENUM:
        number = as_number(raw)
        if number is None or number != int(number) or number < 1:
            raise InvalidWrite("Enter a state number: 1, 2, 3, ...")
        if maximum is not None and number > maximum:
            raise InvalidWrite(f"The state must be at most {maximum:g}")
        return int(number)

    raise InvalidWrite(f"Cannot write a point of kind {kind!r}")


def same_value(kind: str, wanted: Any, actual: Any) -> bool:
    """Did the point end up holding what we wrote? (Allows for 32-bit float rounding.)"""
    if kind == BOOLEAN:
        flag = as_flag(actual)
        return flag is not None and flag == wanted
    a, b = as_number(wanted), as_number(actual)
    if a is None or b is None:
        return False
    if kind == ENUM:
        return a == b
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)


def describe_value(value: Any) -> str:
    """A value as a person would read it, for messages."""
    if value is None:
        return "no value"
    if isinstance(value, bool):
        return "On" if value else "Off"
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return str(value)
