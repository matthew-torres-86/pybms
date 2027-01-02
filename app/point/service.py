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

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.models.device import Device as ApiDevice
from app.audit.models.point_audit import PointWriteAudit
from app.db.crud.devices import get_device_by_id
from app.db.crud.points import get_points_by_point_ids
from app.db.models.point import Point
from app.device.base import DriverManager, DriverUnavailable, PollPoint, ProtocolDriver
from app.device.registry import device_type_registry
from app.point.state_text import state_label, state_options
from app.point.writes import (
    DEFAULT_PRIORITY,
    OPERATOR_PRIORITIES,
    NotAllowed,
    NotFound,
    WriteFailed,
    as_number,
    check_priority,
    coerce_value,
    same_value,
)
from config import get_logger

logger = get_logger(__name__)


@dataclass(slots=True)
class Target:
    point: Point
    device: ApiDevice
    poll_point: PollPoint
    driver: ProtocolDriver | None  # None when no driver is registered for the protocol


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _number(value: Any) -> float | None:
    return as_number(value) if not isinstance(value, str) else None


async def load_target(
    db: AsyncSession, drivers: DriverManager, point_id: int
) -> Target:
    rows = await get_points_by_point_ids(db, [point_id])
    if not rows:
        raise NotFound(f"Point {point_id} does not exist")
    point = rows[0]

    device_row = await get_device_by_id(db, point.device_id)
    if device_row is None:
        raise NotFound(f"The device for point {point_id} does not exist")
    device = device_type_registry.from_db(device_row)

    try:
        driver: ProtocolDriver | None = drivers.get(device.protocol)
    except DriverUnavailable:
        driver = None

    poll_point = PollPoint(point.id, dict(point.config), point.updated_at)
    return Target(point, device, poll_point, driver)


def write_kind(target: Target) -> str | None:
    """analog / binary / multistate if this point may be written, otherwise None."""
    point = target.point
    # getattr with a False default: a point model without the flag is never writable
    if (
        target.driver is None
        or not getattr(point, "enabled", True)
        or not getattr(point, "writable", False)
    ):
        return None
    return target.driver.write_kind(target.poll_point)


def _limits(target: Target) -> tuple[float | None, float | None]:
    config = target.point.config
    return _number(config.get("min_value")), _number(config.get("max_value"))


def _current_value(point: Point) -> Any:
    return point.present_value if getattr(point, "status", None) == "OK" else None


def _shown(target: Target, value: Any) -> str:
    """A value the way the graphic shows it: its state text if the point has one."""
    return str(state_label(target.point.config, value) or as_number(value))


# ---- menu ---------------------------------------------------------------------


def menu(target: Target, can_write: bool) -> dict[str, Any]:
    kind = write_kind(target) if can_write else None
    minimum, maximum = _limits(target)
    value = _current_value(target.point)
    config = target.point.config
    return {
        "point_id": target.point.id,
        "label": _text(getattr(target.point, "name", None)),
        "value": value,
        "text": state_label(
            config, value
        ),  # "Running" for true, say; None if there is no state text
        "states": state_options(
            config, kind
        ),  # the named choices for the Write window, or None
        "units": _text(getattr(target.point, "units", None)),
        "kind": kind,
        "actions": (
            ["write"] if kind else []
        ),  # the route adds "trend" (it needs the database)
        "minimum": minimum,
        "maximum": maximum,
        "priority": DEFAULT_PRIORITY,
        "priorities": list(OPERATOR_PRIORITIES),
    }


# ---- write --------------------------------------------------------------------


async def _audit(db: AsyncSession, **fields: Any) -> None:
    """Record an attempt. A failure to record is logged loudly but never hides the outcome."""
    try:
        db.add(PointWriteAudit(time=datetime.now(timezone.utc), **fields))
        await db.commit()
    except Exception:
        logger.exception("COULD NOT RECORD WRITE AUDIT: %s", fields)
        await db.rollback()


async def write(
    db: AsyncSession,
    target: Target,
    *,
    release: bool,
    raw_value: Any,
    raw_priority: Any,
    actor: str,
) -> dict[str, Any]:
    kind = write_kind(target)
    if kind is None:
        raise NotAllowed("This point cannot be written")
    driver = target.driver
    assert driver is not None  # write_kind() is None without a driver

    priority = check_priority(raw_priority)  # InvalidWrite -> 422
    minimum, maximum = _limits(target)
    value = None if release else coerce_value(kind, raw_value, minimum, maximum)

    record = {
        "point_id": target.point.id,
        "actor": actor[:128],
        "action": "release" if release else "write",
        "priority": priority,
        "old_value": _current_value(target.point),  # the last polled value
        "new_value": value,
    }
    logger.warning(
        "WRITE point=%s by=%s action=%s value=%r priority=%s",
        target.point.id,
        actor,
        record["action"],
        value,
        priority,
    )

    # ---- send
    try:
        if not driver.is_connected:
            raise WriteFailed(f"The {target.device.protocol} connection is down")
        await driver.write_point(target.device, target.poll_point, value, priority)
    except WriteFailed as exc:
        await _audit(db, **record, success=False, error=str(exc))
        raise
    except Exception as exc:  # a driver bug or an unexpected library error
        logger.exception("Unexpected error writing point %s", target.point.id)
        await _audit(db, **record, success=False, error=f"{type(exc).__name__}: {exc}")
        raise WriteFailed("The write failed unexpectedly. See the server log.") from exc

    # ---- read back. BAC0 can log a refusal instead of raising it, so this is
    # how we know the write took effect, and it shows when a higher-priority
    # command is still in control.
    after: Any = None
    try:
        results = await driver.read_points(target.device, [target.poll_point])
        if results and results[0].status == "OK":
            after = results[0].value
    except Exception:
        logger.exception("Read-back after writing point %s failed", target.point.id)

    if release:
        confirmed = True  # nothing specific to compare: the point falls back to a lower priority
        message = f"Released priority {priority}."
        if after is not None:
            message += f" The point now reads {_shown(target, after)}."
    elif after is None:
        confirmed = False
        message = "Sent, but the new value could not be read back to confirm it."
    elif same_value(kind, value, after):
        confirmed = True
        message = f"Written. The point reads {_shown(target, after)}."
    else:
        confirmed = False
        message = (
            f"Sent at priority {priority}, but the point reads {_shown(target, after)}. "
            "A higher-priority command may be in control, or the device ignored the write."
        )

    await _audit(
        db,
        **record,
        success=True,
        read_back=after,
        error=None if confirmed else message,
    )
    return {
        "ok": True,
        "confirmed": confirmed,
        "released": release,
        "priority": priority,
        "value": after,
        "message": message,
    }
