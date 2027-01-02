"""
The timeseries database.

SqlSampleStore keeps trend samples in a SQL database of its own, apart from the one
holding points and extensions:

    TIMESERIES_DATABASE_URL=postgresql+asyncpg://user:pw@host/bms_ts     TimescaleDB, in production
    TIMESERIES_DATABASE_URL=sqlite+aiosqlite:///./trends.db               a file, for development

On PostgreSQL the table becomes a TimescaleDB hypertable when the extension can be
used (it is created if your user may), and is an ordinary table otherwise. On
SQLite it is an ordinary table. Either way the same code reads and writes it.

Its table is NOT on your main Base.metadata, so Alembic never sees it: the store
creates it itself, when first used. That is safe to repeat. If the timeseries database
is down when the app starts, nothing fails: the table is created on first use.

Anything else (InfluxDB, QuestDB ...) can replace this class: the engine and routes
only call the methods below.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.trends.records import Bucket, Sample
from app.trends.sql import (
    BOUNDS,
    DELETE_POINT,
    LATEST,
    MAKE_HYPERTABLE,
    RANGE,
    TIMESCALE_INSTALL,
    TIMESCALE_INSTALLED,
    buckets,
    create_table,
    from_db_bucket,
    from_db_time,
    insert,
    to_db_time,
)
from config import get_logger

logger = get_logger(__name__)


def _sqlite_pragmas(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")  # readers do not block the writer
    cursor.execute("PRAGMA synchronous=NORMAL")  # safe with WAL; much faster
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


class SqlSampleStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self.dialect: str = engine.dialect.name  # "sqlite" or "postgresql"
        self.timescale: bool = False  # set once the table is known to be a hypertable
        self._ready = False
        self._setup = asyncio.Lock()

    @classmethod
    def from_url(cls, url: str) -> SqlSampleStore:
        parsed = make_url(url)
        if parsed.get_backend_name() == "sqlite" and parsed.database not in (
            None,
            "",
            ":memory:",
        ):
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        engine = create_async_engine(url, pool_pre_ping=True)
        if engine.dialect.name == "sqlite":
            event.listen(engine.sync_engine, "connect", _sqlite_pragmas)
        return cls(engine)

    # ---- the table ---------------------------------------------------------------------

    async def ensure_schema(self) -> None:
        """Create the table if it is not there (and make it a hypertable if it can be). Safe to repeat."""
        async with self._setup:
            if self._ready:
                return
            async with self._engine.begin() as conn:
                await conn.execute(text(create_table(self.dialect)))
            if self.dialect == "postgresql":
                await self._use_timescale()
            self._ready = True
            logger.info(
                "Trend samples are stored in %s%s",
                self.dialect,
                " with TimescaleDB" if self.timescale else "",
            )

    async def _use_timescale(self) -> None:
        try:
            async with self._engine.begin() as conn:
                if (await conn.execute(text(TIMESCALE_INSTALLED))).first() is None:
                    await conn.execute(text(TIMESCALE_INSTALL))
                await conn.execute(text(MAKE_HYPERTABLE))
            self.timescale = True
        except Exception as exc:  # no extension, or not permitted: a plain table works
            self.timescale = False
            logger.warning(
                "TimescaleDB is not available (%s); using a plain PostgreSQL table", exc
            )

    # ---- writing -----------------------------------------------------------------------

    async def write(self, samples: Sequence[Sample]) -> None:
        """Store samples in one transaction. A sample for a (point, time) already stored is ignored."""
        if not samples:
            return
        await self.ensure_schema()
        rows = [
            {
                "point_id": s.point_id,
                "time": from_db_time(to_db_time(self.dialect, s.time)),
                "value": s.value,
            }
            for s in samples
        ]
        async with self._engine.begin() as conn:
            await conn.execute(text(insert(self.dialect)), rows)

    async def delete_point(self, point_id: int) -> None:
        """Remove a point's whole history."""
        await self.ensure_schema()
        async with self._engine.begin() as conn:
            await conn.execute(text(DELETE_POINT), {"point_id": point_id})

    # ---- reading -----------------------------------------------------------------------

    async def read(
        self, point_id: int, start: datetime, end: datetime, limit: int
    ) -> list[tuple[datetime, float]]:
        """Samples from start (inclusive) to end (exclusive), oldest first: [(time, value)]."""
        await self.ensure_schema()
        params = {
            "point_id": point_id,
            "start": to_db_time(self.dialect, start),
            "end": to_db_time(self.dialect, end),
            "limit": limit,
        }
        async with self._engine.connect() as conn:
            rows = (await conn.execute(text(RANGE), params)).all()
        return [(from_db_time(t), float(v)) for t, v in rows]

    async def read_buckets(
        self, point_id: int, start: datetime, end: datetime, bucket_s: int, limit: int
    ) -> list[Bucket]:
        """The same range summarised in bucket_s-second stretches, oldest first."""
        await self.ensure_schema()
        params = {
            "point_id": point_id,
            "start": to_db_time(self.dialect, start),
            "end": to_db_time(self.dialect, end),
            "bucket": int(bucket_s),
            "limit": limit,
        }
        async with self._engine.connect() as conn:
            rows = (await conn.execute(text(buckets(self.dialect)), params)).all()
        return [
            Bucket(from_db_bucket(b), float(a), float(lo), float(hi))
            for b, a, lo, hi, n in rows
        ]

    async def latest(self, point_id: int) -> Sample | None:
        await self.ensure_schema()
        async with self._engine.connect() as conn:
            row = (await conn.execute(text(LATEST), {"point_id": point_id})).first()
        return (
            None
            if row is None
            else Sample(point_id, from_db_time(row[0]), float(row[1]))
        )

    async def bounds(self, point_id: int) -> tuple[datetime, datetime] | None:
        """(first, last) sample times, or None if there are no samples."""
        await self.ensure_schema()
        async with self._engine.connect() as conn:
            first, last = (
                await conn.execute(text(BOUNDS), {"point_id": point_id})
            ).one()
        return None if first is None else (from_db_time(first), from_db_time(last))

    async def close(self) -> None:
        await self._engine.dispose()
