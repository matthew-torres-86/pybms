"""
Trend extensions in the main database.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.point import Point
from app.trends.models import TrendExtension
from app.trends.records import TrendSetup
from app.trends.sampling import DISCRETE_KINDS
from app.trends.schemas import TrendCreate, TrendUpdate


class TrendExists(Exception):
    """The point already has a trend extension."""


async def get_for_point(db: AsyncSession, point_id: int) -> TrendExtension | None:
    return await db.scalar(
        select(TrendExtension).where(TrendExtension.point_id == point_id)
    )


async def has_trend(db: AsyncSession, point_id: int) -> bool:
    """Does this point have a trend extension (enabled or not)? One cheap indexed lookup."""
    return (
        await db.scalar(
            select(TrendExtension.id)
            .where(TrendExtension.point_id == point_id)
            .limit(1)
        )
        is not None
    )


async def list_all(db: AsyncSession) -> Sequence[TrendExtension]:
    return (
        await db.scalars(select(TrendExtension).order_by(TrendExtension.point_id))
    ).all()


async def create(db: AsyncSession, point_id: int, data: TrendCreate) -> TrendExtension:
    if await db.get(Point, point_id) is None:
        raise LookupError(f"Point {point_id} does not exist")
    if await get_for_point(db, point_id) is not None:
        raise TrendExists(f"Point {point_id} already has a trend")
    ext = TrendExtension(
        point_id=point_id, enabled=data.enabled, config=data.config.to_stored()
    )
    db.add(ext)
    try:
        await db.commit()
    except IntegrityError:  # two requests at once: the unique index decided
        await db.rollback()
        raise TrendExists(f"Point {point_id} already has a trend") from None
    await db.refresh(ext)
    return ext


async def update(
    db: AsyncSession, ext: TrendExtension, data: TrendUpdate
) -> TrendExtension:
    if "enabled" in data.model_fields_set and data.enabled is not None:
        ext.enabled = data.enabled
    if "config" in data.model_fields_set and data.config is not None:
        ext.config = data.config.to_stored()  # replaces the whole config
    await db.commit()
    await db.refresh(ext)
    return ext


async def delete(db: AsyncSession, ext: TrendExtension) -> None:
    await db.delete(ext)
    await db.commit()


async def enabled_for_engine(db: AsyncSession) -> list[TrendSetup]:
    """Every enabled trend with whether its point is on/off or multistate, for the engine."""
    rows = await db.execute(
        select(TrendExtension.point_id, TrendExtension.config, Point.type)
        .join(Point, Point.id == TrendExtension.point_id)
        .where(TrendExtension.enabled.is_(True))
    )
    return [
        TrendSetup(
            point_id, dict(config or {}), str(kind or "").lower() in DISCRETE_KINDS
        )
        for point_id, config, kind in rows.all()
    ]
