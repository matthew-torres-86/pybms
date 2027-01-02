"""
Starting the trend engine with the app.

In your lifespan, after the PointBus exists (next to where the alarm engine starts):

    from app.trends import wiring

    store = wiring.open_store()                      # reads TIMESERIES_DATABASE_URL
    trends = wiring.build_engine(AsyncSessionLocal, store)
    await trends.start(bus)
    app.state.trend_store = store                    # the routes read samples through this
    app.state.trends = trends                        # and tell it when an extension changes
    ...
    yield
    ...
    await trends.stop()                              # writes what is still buffered
    await store.close()

and include the router once:

    from app.trends.routes import router as trends_router
    app.include_router(trends_router)

Set TIMESERIES_DATABASE_URL to the timeseries database:

    postgresql+asyncpg://user:password@host/bms_ts        (TimescaleDB is used if it can be)
    sqlite+aiosqlite:///./trends.db                       (the default: a file, for development)

If the timeseries database is not reachable when the app starts, the app still starts:
samples are held in memory and written when it comes back (see engine.py).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud import trends as crud
from app.trends.engine import TrendEngine
from app.trends.store import SqlSampleStore

DEFAULT_URL = "sqlite+aiosqlite:///./data/trends.db"


def open_store(url: str | None = None) -> SqlSampleStore:
    return SqlSampleStore.from_url(
        url or os.getenv("TIMESERIES_DATABASE_URL") or DEFAULT_URL
    )


def build_engine(
    session_factory: Callable[[], Any], store: SqlSampleStore, **options: Any
) -> TrendEngine:
    """An engine that reads its extensions through `session_factory` (your AsyncSessionLocal)."""

    async def load_enabled():
        session: AsyncSession
        async with session_factory() as session:
            return await crud.enabled_for_engine(session)

    return TrendEngine(load_enabled, store, **options)
