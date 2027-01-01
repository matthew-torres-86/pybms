"""
Background poller: reads every enabled point through the protocol drivers and
stores the results in the database.

Per cycle:
  1. Load enabled devices and points (short DB session, then released)
  2. Read devices concurrently through DriverManager (NO DB session held
     during slow network I/O)
  3. Write all results in a single transaction:
       points.present_value / quality / value_updated_at / last_error
       devices.last_seen   (only if at least one point read succeeded)

A read that fails keeps the previous present_value and flips quality to BAD,
so a UI can show "last known value, stale" instead of nothing.

Unreachable devices back off exponentially (interval, 2x, 4x ... max_backoff)
so one dead controller cannot eat the whole cycle.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.models.device import Device as ApiDevice
from app.db.models.device import Device
from app.db.models.point import Point
from app.device.base import (
    DriverManager,
    PointValue,
    PollPoint,
)
from app.device.registry import device_type_registry
from app.graphics.sse_routes import PointBus
from app.point.state_text import state_label
from config import get_logger

logger = get_logger(__name__)


@dataclass(slots=True)
class _Job:
    device_id: int  # devices.id
    device: ApiDevice  # concrete subclass built by the registry
    points: list[PollPoint]


@dataclass(slots=True)
class _Outcome:
    job: _Job
    values: list[PointValue]  # same order as job.points

    @property
    def any_good(self) -> bool:
        return any(v.status == "OK" for v in self.values)


@dataclass(slots=True)
class _Health:
    failures: int = 0
    next_try: float = 0.0  # time.monotonic() value


class Poller:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        drivers: DriverManager,
        *,
        interval: float = 10.0,
        device_timeout: float = 30.0,
        max_concurrent: int = 4,
        max_backoff: float = 300.0,
        bus: PointBus | None = None,
    ) -> None:
        self._bus = bus
        self._session_factory = session_factory
        self._drivers = drivers
        self._interval = interval
        self._device_timeout = device_timeout
        self._max_backoff = max_backoff
        self._sem = asyncio.Semaphore(max_concurrent)
        self._health: dict[int, _Health] = {}

    # ---- main loop -----------------------------------------------------------

    async def run(self) -> None:
        logger.info("Poller started (interval %.1fs)", self._interval)
        while True:
            started = time.monotonic()
            try:
                await self.poll_once()
            except (
                Exception
            ):  # CancelledError is not an Exception, so shutdown still works
                logger.exception("Poll cycle failed")
            elapsed = time.monotonic() - started
            if elapsed > self._interval:
                logger.warning(
                    "Poll cycle took %.1fs, longer than the %.1fs interval",
                    elapsed,
                    self._interval,
                )
            await asyncio.sleep(max(0.0, self._interval - elapsed))

    async def poll_once(self) -> None:
        jobs = await self._load_jobs()
        now = time.monotonic()
        due = [
            j for j in jobs if self._health.get(j.device_id, _Health()).next_try <= now
        ]
        if not due:
            return

        outcomes = await asyncio.gather(*(self._poll_device(j) for j in due))
        for outcome in outcomes:
            self._record_health(outcome)
        await self._store(outcomes)

        online = sum(1 for o in outcomes if o.any_good)
        logger.debug(
            "Polled %d devices (%d responding, %d backed off)",
            len(due),
            online,
            len(jobs) - len(due),
        )

    # ---- step 1: load -------------------------------------------------------

    async def _load_jobs(self) -> list[_Job]:
        async with self._session_factory() as session:
            devices = (
                await session.scalars(
                    select(Device).where(Device.enabled.is_(True)).order_by(Device.id)
                )
            ).all()
            if not devices:
                return []
            rows = (
                await session.scalars(
                    select(Point).where(
                        Point.enabled.is_(True),
                        Point.device_id.in_([d.id for d in devices]),
                    )
                )
            ).all()

            by_device: dict[int, list[PollPoint]] = defaultdict(list)
            for row in rows:
                by_device[row.device_id].append(
                    PollPoint(row.id, dict(row.config), row.updated_at)
                )

            jobs: list[_Job] = []
            for row in devices:
                points = by_device.get(row.id)
                if not points:
                    continue
                try:
                    model = device_type_registry.from_db(row)
                except Exception:
                    # unregistered protocol, or a config the model cannot parse
                    logger.exception(
                        "Skipping device %r: cannot build device model", row.name
                    )
                    continue
                jobs.append(_Job(row.id, model, points))
            return jobs

    # ---- step 2: read -------------------------------------------------------

    async def _poll_device(self, job: _Job) -> _Outcome:
        error: str
        async with self._sem:
            try:
                values = await asyncio.wait_for(
                    self._drivers.read(job.device, job.points),
                    timeout=self._device_timeout,
                )
                by_id = {v.id: v for v in values}
                return _Outcome(
                    job,
                    [
                        by_id.get(p.id)
                        or PointValue(p.id, None, "FAULT", "driver returned no value")
                        for p in job.points
                    ],
                )
            except TimeoutError:
                error = f"poll timed out after {self._device_timeout:.0f}s"
            except Exception as exc:
                logger.exception("Driver error polling %s", job.device.name)
                error = f"{type(exc).__name__}: {exc}"

        return _Outcome(
            job, [PointValue(p.id, None, "FAULT", error) for p in job.points]
        )

    def _record_health(self, outcome: _Outcome) -> None:
        device_id = outcome.job.device_id
        name = outcome.job.device.name
        if outcome.any_good:
            if device_id in self._health:
                logger.info("Device %s is back online", name)
                del self._health[device_id]
            return

        health = self._health.setdefault(device_id, _Health())
        health.failures += 1
        delay = min(self._interval * 2**health.failures, self._max_backoff)
        health.next_try = time.monotonic() + delay
        if health.failures == 1:
            logger.warning("Device %s is not responding", name)
        else:
            logger.debug("Device %s still down, retrying in %.0fs", name, delay)

    # ---- step 3: store ------------------------------------------------------

    async def _store(self, outcomes: list[_Outcome]) -> None:
        now = datetime.now(timezone.utc)
        good: list[dict] = []
        bad: list[dict] = []
        seen: list[int] = []
        updates: dict[int, dict] = {}  # published to WebSocket clients after commit

        for outcome in outcomes:
            if outcome.any_good:
                seen.append(outcome.job.device_id)
            for point, value in zip(outcome.job.points, outcome.values):
                updates[point.id] = {
                    "value": value.value if value.status == "OK" else None,
                    "text": (
                        state_label(point.config, value.value)
                        if value.status == "OK"
                        else None
                    ),  # new
                    "quality": value.status,
                    "time": value.timestamp.isoformat(),
                }
                # Passing updated_at explicitly stops the column's onupdate from
                # bumping it, so updated_at keeps meaning "configuration last
                # changed" and not "last polled".
                if value.status == "OK":
                    good.append(
                        {
                            "id": point.id,
                            "present_value": value.value,
                            "status": value.status,
                            "value_updated_at": value.timestamp,
                            "last_error": None,
                            "updated_at": point.updated_at,
                        }
                    )
                else:
                    bad.append(
                        {
                            "id": point.id,
                            "status": value.status,
                            "last_error": (value.error or "")[:500],
                            "updated_at": point.updated_at,
                        }
                    )

        try:
            async with self._session_factory() as session, session.begin():
                # ORM bulk UPDATE by primary key: one executemany per group
                if good:
                    await session.execute(update(Point), good)
                if bad:
                    await session.execute(update(Point), bad)
                if seen:
                    await session.execute(
                        update(Device)
                        .where(Device.id.in_(seen))
                        .values(last_seen=now, updated_at=Device.updated_at)
                    )
        except Exception:
            logger.exception("Failed to store poll results")
        else:
            # After the commit, so a client never sees a value the database does not have
            if self._bus is not None:
                self._bus.publish(updates)
