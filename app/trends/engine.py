"""
Trend engine.

Listens to the same PointBus as the alarm engine and the browser graphics. For every
point with an enabled trend extension it keeps a Sampler (sampling.py), which decides
which readings are worth recording. Recorded samples are collected in memory and
written to the timeseries database in batches by a separate task:

    bus --> _consume --> Sampler.offer --> buffer --> _flush_loop --> store.write

The two halves are separate tasks on purpose. The bus keeps only the latest value per
point for a slow consumer, so the part that reads it must never wait on a database.
Here it only makes a decision and appends to a list.

If the timeseries database is down, samples stay in the buffer and the write is retried
with a growing delay (up to a minute). The buffer is bounded: if the outage outlasts it,
the OLDEST samples are dropped (and counted) rather than memory growing. On shutdown
it makes one last attempt to write what is left.

After a restart each Sampler is seeded from the last sample stored, so the first reading
is not recorded twice and the schedule and change-of-value baseline carry on.

Call reload() after trend extensions are created, edited or deleted.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from app.trends.records import Sample, TrendSetup
from app.trends.sampling import (
    Reading,
    Sampler,
    TrendRule,
    describe_config,
    parse_readings,
)
from config import get_logger

if TYPE_CHECKING:
    from app.services.bus import PointBus, Subscription

logger = get_logger(__name__)

MAX_RETRY_DELAY_S = 60.0


class TrendEngine:
    def __init__(
        self,
        load_enabled: Callable[[], Awaitable[Sequence[TrendSetup]]],
        store: Any,
        *,
        flush_interval_s: float = 5.0,
        batch_size: int = 1000,
        max_buffered: int = 50_000,
        seed_timeout_s: float = 3.0,
    ) -> None:
        self._load_enabled = load_enabled
        self._store = store
        self._flush_interval_s = flush_interval_s
        self._batch_size = batch_size
        self._max_buffered = max_buffered
        self._seed_timeout_s = seed_timeout_s

        self._samplers: dict[int, Sampler] = {}  # points.id -> Sampler
        self._buffer: deque[Sample] = deque()
        self._lock = asyncio.Lock()  # on_updates and the swap in reload() take turns
        self._reload_lock = asyncio.Lock()  # one reload at a time
        self._flush_lock = asyncio.Lock()  # one flush at a time
        self._wake = asyncio.Event()  # set when a full batch is waiting
        self._bus: PointBus | None = None
        self._sub: Subscription | None = None
        self._tasks: list[asyncio.Task] = []

        # for stats()
        self._written = 0
        self._dropped = 0
        self._by_reason: Counter[str] = Counter()
        self._last_write: datetime | None = None
        self._last_error: str | None = None
        self._failures = 0  # in a row
        self._warned: dict[str, float] = {}

    # ---- lifecycle -----------------------------------------------------------------------

    async def start(self, bus: PointBus) -> None:
        # Subscribe first, with no points, so nothing published while the extensions
        # load is missed; reload() fills in the real IDs.
        self._bus = bus
        self._sub = bus.subscribe(set())
        try:
            await self.reload()
        except (
            BaseException
        ):  # could not load the extensions: do not leave a subscription behind
            self._sub.close()
            self._sub = None
            raise
        self._tasks = [
            asyncio.create_task(self._consume(self._sub), name="trend-engine"),
            asyncio.create_task(self._flush_loop(), name="trend-flush"),
        ]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks = []
        if self._sub is not None:
            self._sub.close()
            self._sub = None
        try:
            await asyncio.wait_for(self.flush_once(), timeout=10)
        except Exception:  # a timeout or anything else: we are leaving anyway
            pass
        if self._buffer:
            logger.error(
                "Stopped with %d trend sample(s) that could not be written",
                len(self._buffer),
            )

    async def _consume(self, sub: Subscription) -> None:
        while True:
            batch = await sub.next()
            try:
                readings, malformed = parse_readings(batch)
                if malformed:
                    self._warn_rarely(
                        "malformed",
                        "Ignoring malformed point update(s): %s",
                        ", ".join(malformed[:5]),
                    )
                await self.on_updates(readings)
            except Exception:  # one bad batch must not kill the engine
                logger.exception("Trend sampling failed")

    # ---- which points are trended ----------------------------------------------------------

    async def reload(self) -> None:
        """Re-read the enabled trend extensions. A point whose settings did not change keeps its
        Sampler (so editing one extension never causes a duplicate sample on another).
        """
        async with self._reload_lock:
            setups = await self._load_enabled()
            async with self._lock:
                current = dict(self._samplers)

            fresh: dict[int, Sampler] = {}
            seeding_failed = 0
            for setup in setups:
                try:
                    rule = TrendRule.from_config(setup.config)
                except ValueError as exc:  # a hand-edited row: skip it, keep the rest
                    logger.error(
                        "Ignoring the trend on point %s: %s", setup.point_id, exc
                    )
                    continue
                old = current.get(setup.point_id)
                if (
                    old is not None
                    and old.rule == rule
                    and old.discrete == setup.discrete
                ):
                    fresh[setup.point_id] = old
                    continue
                sampler = Sampler(rule, discrete=setup.discrete)
                if (
                    seeding_failed < 3
                ):  # after three failures in a row the database is plainly unwell
                    if not await self._seed(sampler, setup.point_id):
                        seeding_failed += 1
                    else:
                        seeding_failed = 0
                fresh[setup.point_id] = sampler

            async with self._lock:
                self._samplers = fresh
                if self._sub is not None:
                    self._sub.ids = set(fresh)
        logger.info("Trend engine is recording %d point(s)", len(fresh))

    async def _seed(self, sampler: Sampler, point_id: int) -> bool:
        """Carry on from the last stored sample. False if the store could not be asked."""
        try:
            latest = await asyncio.wait_for(
                self._store.latest(point_id), timeout=self._seed_timeout_s
            )
        except Exception as exc:
            self._warn_rarely(
                "seed",
                "Could not read the last trend sample of point %s (%r); starting fresh",
                point_id,
                exc,
            )
            return False
        if latest is not None:
            sampler.seed(latest.time, latest.value)
        return True

    # ---- deciding -----------------------------------------------------------------------------

    async def on_updates(self, readings: Sequence[Reading]) -> None:
        async with self._lock:
            for reading in readings:
                sampler = self._samplers.get(reading.point_id)
                if sampler is None or not reading.ok:
                    continue
                logged = sampler.offer(reading.time, reading.value)
                if logged is not None:
                    self._buffer.append(
                        Sample(reading.point_id, logged.time, logged.value)
                    )
                    self._by_reason[logged.reason] += 1
            self._trim()
        if len(self._buffer) >= self._batch_size:
            self._wake.set()

    def _trim(self) -> None:
        """Keep the buffer within its limit by dropping the OLDEST samples."""
        over = len(self._buffer) - self._max_buffered
        if over > 0:
            for _ in range(over):
                self._buffer.popleft()
            self._dropped += over
            self._warn_rarely(
                "dropped",
                "Trend buffer is full (the timeseries database is not accepting writes): dropped %d sample(s)",
                over,
            )

    # ---- writing -------------------------------------------------------------------------------

    async def flush_once(self) -> int:
        """Write what is buffered, a batch at a time. Returns how many samples were written.
        If the store fails, the batch goes back to the front of the buffer for the next try.
        """
        written = 0
        async with self._flush_lock:
            while self._buffer:
                chunk = [
                    self._buffer.popleft()
                    for _ in range(min(self._batch_size, len(self._buffer)))
                ]
                try:
                    await self._store.write(chunk)
                except Exception as exc:
                    self._buffer.extendleft(
                        reversed(chunk)
                    )  # back in its place, in order
                    self._trim()
                    self._failures += 1
                    self._last_error = f"{type(exc).__name__}: {exc}"
                    self._warn_rarely(
                        "write",
                        "Could not write %d trend sample(s) (%s); will retry",
                        len(chunk),
                        self._last_error,
                    )
                    return written
                written += len(chunk)
                self._written += len(chunk)
                self._last_write = datetime.now(timezone.utc)
            if written or self._failures:
                if self._failures:
                    logger.info("Trend samples are being written again")
                self._failures = 0
                self._last_error = None
        return written

    async def _flush_loop(self) -> None:
        delay = self._flush_interval_s
        while True:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            self._wake.clear()
            try:
                await self.flush_once()
            except Exception:
                logger.exception("Trend flush failed")
                self._failures += 1
            # after a failure wait longer each time, up to a minute; afterwards go back to normal
            delay = (
                min(
                    self._flush_interval_s * 2 ** min(self._failures, 6),
                    MAX_RETRY_DELAY_S,
                )
                if self._failures
                else self._flush_interval_s
            )

    def discard_buffered(self, point_id: int) -> int:
        """Forget the samples of this point that are waiting to be written. Used when its history is
        being deleted, so that they cannot reappear afterwards. Returns how many were discarded.
        """
        kept = deque(sample for sample in self._buffer if sample.point_id != point_id)
        discarded = len(self._buffer) - len(kept)
        self._buffer = kept
        return discarded

    # ---- reporting -----------------------------------------------------------------------------

    def _warn_rarely(self, key: str, message: str, *args: Any) -> None:
        """A warning, but at most once a minute for each kind, so an outage does not flood the log."""
        now = time.monotonic()
        if now - self._warned.get(key, -1e9) >= 60:
            self._warned[key] = now
            logger.warning(message, *args)

    def describe(self, point_id: int) -> str | None:
        sampler = self._samplers.get(point_id)
        if sampler is None:
            return None
        return describe_config(
            {
                "interval_s": sampler.rule.interval_s,
                "cov_threshold": sampler.rule.cov_threshold,
            }
        )

    def stats(self) -> dict[str, Any]:
        return {
            "points": len(self._samplers),
            "buffered": len(self._buffer),
            "written": self._written,
            "dropped": self._dropped,
            "recorded_by": dict(
                self._by_reason
            ),  # how many samples each trigger caused
            "last_write": (
                self._last_write.isoformat(timespec="seconds")
                if self._last_write
                else None
            ),
            "last_error": self._last_error,
        }
