"""
Everything the pages read from the database, in one place.

Each function takes the session and returns plain rows (ORM objects or counts);
turning them into what a page shows is views.py's job. Keeping the SQL here means
the routes can be tested with stand-ins for it.

Adjust the model imports if your modules are named differently.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.alarm.models.alarm_extension import AlarmExtension
from app.db.crud.alarms import alarmed_point_ids, list_active, list_events
from app.db.crud.points import get_points_by_point_ids  # your get_points_by_point_ids
from app.db.models.device import Device
from app.db.models.point import Point


async def count_active_alarms(db: AsyncSession) -> int:
    """How many enabled alarms are in the ALARM state. Shown in the navigation on every page."""
    stmt = (
        select(func.count())
        .select_from(AlarmExtension)
        .where(AlarmExtension.state == "ALARM", AlarmExtension.enabled.is_(True))
    )
    return await db.scalar(stmt) or 0


async def count_points(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(Point)) or 0


async def devices_with_point_counts(db: AsyncSession) -> list[tuple[Device, int]]:
    """Every device with how many points it has. Two queries, however many devices there are."""
    devices = (await db.scalars(select(Device).order_by(Device.name))).all()
    counts = dict(
        (
            await db.execute(
                select(Point.device_id, func.count(Point.id)).group_by(Point.device_id)
            )
        ).all()
    )
    return [(device, counts.get(device.id, 0)) for device in devices]


async def device_names(db: AsyncSession) -> dict[int, str]:
    rows = await db.execute(select(Device.id, Device.name).order_by(Device.name))
    return {device_id: name for device_id, name in rows.all()}


def _like(text: str) -> str:
    """Text for LIKE with its wildcards made literal, so searching for "50%" finds "50%"."""
    return (
        "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    )


async def find_points(
    db: AsyncSession, query: str, device_id: int | None, limit: int, offset: int
) -> tuple[list[Point], int]:
    """One page of points, in ID order, and how many match in all.
    A number in `query` finds that point; any other text matches names."""
    query = query.strip()
    conditions = []
    if (
        query.isascii() and query.isdigit() and len(query) <= 18
    ):  # 18 digits always fit the database's integer
        conditions.append(Point.id == int(query))
    elif query:
        conditions.append(Point.name.ilike(_like(query), escape="\\"))
    if device_id is not None:
        conditions.append(Point.device_id == device_id)

    matching = select(Point).where(*conditions)
    total = await db.scalar(select(func.count()).select_from(matching.subquery())) or 0
    rows = (
        await db.scalars(matching.order_by(Point.id).limit(limit).offset(offset))
    ).all()
    return list(rows), total


async def points_by_id(db: AsyncSession, ids: Iterable[int]) -> dict[int, Point]:
    wanted = sorted(set(ids))
    if not wanted:
        return {}
    return {point.id: point for point in await get_points_by_point_ids(db, wanted)}


async def alarmed(db: AsyncSession, point_ids: Sequence[int]) -> set[int]:
    return await alarmed_point_ids(db, point_ids)


async def active_alarms(db: AsyncSession) -> Sequence[AlarmExtension]:
    return await list_active(db)


async def recent_events(db: AsyncSession, limit: int = 100):
    return await list_events(db, limit=limit)
