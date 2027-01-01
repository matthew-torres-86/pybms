"""
Database operations for alarms. Like your other crud modules, these commit.

ValueError  -> the request is not valid for this alarm (the route returns 422)
LookupError -> the point does not exist (the route returns 404)
"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.alarm.models.alarm_event import (
    AlarmEvent,
)
from app.alarm.models.alarm_extension import (
    AlarmExtension,
    BooleanAlarmExtension,
    NumericAlarmExtension,
)
from app.api.models.alarm import (
    AlarmCreate,
    AlarmUpdate,
    NumericAlarmCreate,
    check_limits,
)
from app.db.models.point import Point


async def get_alarm(db: AsyncSession, alarm_id: int) -> AlarmExtension | None:
    return await db.get(AlarmExtension, alarm_id)


async def list_for_point(db: AsyncSession, point_id: int) -> Sequence[AlarmExtension]:
    result = await db.scalars(
        select(AlarmExtension)
        .where(AlarmExtension.point_id == point_id)
        .order_by(AlarmExtension.id)
    )
    return result.all()


async def list_active(db: AsyncSession) -> Sequence[AlarmExtension]:
    result = await db.scalars(
        select(AlarmExtension)
        .where(AlarmExtension.state == "ALARM", AlarmExtension.enabled.is_(True))
        .order_by(AlarmExtension.state_since)
    )
    return result.all()


async def list_events(
    db: AsyncSession,
    point_id: int | None = None,
    extension_id: int | None = None,
    limit: int = 100,
) -> Sequence[AlarmEvent]:
    stmt = select(AlarmEvent).order_by(AlarmEvent.time.desc(), AlarmEvent.id.desc())
    if point_id is not None:
        stmt = stmt.where(AlarmEvent.point_id == point_id)
    if extension_id is not None:
        stmt = stmt.where(AlarmEvent.extension_id == extension_id)
    return (await db.scalars(stmt.limit(limit))).all()


async def create_alarm(
    db: AsyncSession, point_id: int, data: AlarmCreate
) -> AlarmExtension:
    if await db.get(Point, point_id) is None:
        raise LookupError(f"Point {point_id} does not exist")

    common = dict(
        point_id=point_id, name=data.name, enabled=data.enabled, delay_s=data.delay_s
    )
    if isinstance(data, NumericAlarmCreate):
        ext: AlarmExtension = NumericAlarmExtension(
            **common, low_limit=data.low_limit, high_limit=data.high_limit
        )
    else:
        ext = BooleanAlarmExtension(**common, alarm_state=data.alarm_state)

    db.add(ext)
    await db.commit()
    await db.refresh(ext)
    return ext


async def update_alarm(
    db: AsyncSession, ext: AlarmExtension, data: AlarmUpdate
) -> AlarmExtension:
    patch = data.model_dump(exclude_unset=True)

    for field in ("enabled", "delay_s"):  # these cannot be cleared
        if field in patch and patch[field] is None:
            raise ValueError(f"{field} cannot be null")

    if isinstance(ext, NumericAlarmExtension):
        if "alarm_state" in patch:
            raise ValueError("alarm_state does not apply to a numeric alarm")
        check_limits(
            patch.get("low_limit", ext.low_limit),
            patch.get("high_limit", ext.high_limit),
        )
    elif isinstance(ext, BooleanAlarmExtension):
        if "low_limit" in patch or "high_limit" in patch:
            raise ValueError("Limits do not apply to a boolean alarm")
        if "alarm_state" in patch and patch["alarm_state"] is None:
            raise ValueError("alarm_state cannot be null")

    for field, value in patch.items():
        setattr(ext, field, value)
    await db.commit()
    await db.refresh(ext)
    return ext


async def delete_alarm(db: AsyncSession, ext: AlarmExtension) -> None:
    await db.delete(ext)  # its events are kept (extension_id becomes NULL)
    await db.commit()


async def alarmed_point_ids(db: AsyncSession, point_ids: Sequence[int]) -> set[int]:
    """Which of these points currently have an enabled alarm in the ALARM state?
    Used for the first message a browser graphic receives."""
    if not point_ids:
        return set()
    result = await db.scalars(
        select(AlarmExtension.point_id)
        .where(
            AlarmExtension.point_id.in_(list(point_ids)),
            AlarmExtension.state == "ALARM",
            AlarmExtension.enabled.is_(True),
        )
        .distinct()
    )
    return set(result.all())
