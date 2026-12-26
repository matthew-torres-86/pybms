"""
Alarm engine.

Holds an in-memory Rule for every enabled alarm extension, indexed by point.
It is a consumer of the same PointBus the SSE stream uses: it keeps one
Subscription for the points that have alarms and runs a background task that
waits for batches from the poller. When a rule changes state it writes, in ONE
transaction:

  alarm_extensions.state / state_since   current state (survives restarts)
  alarm_events                           a history row

Because it runs in its own task, alarm database work never delays the poller.

After saving a transition (and after every reload) it publishes {"alarm": true/false}
for the affected points on the same bus, which is how browser graphics learn
that a point went into or out of alarm.

Timers (the delay countdown) live in memory only. After a restart every alarm
resumes from its saved state and any in-progress countdown starts again.

Because the bus coalesces, a consumer that falls behind sees the latest value
per point and skips the ones in between. Transitions depend on how long a value
stays out of limits, not on every sample, so this does not lose alarms.

Call `reload()` after alarm extensions are created, edited or deleted.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.alarm.evaluator import ALARM, Rule, Snapshot, describe, is_abnormal, step
from app.alarm.models.alarm_event import AlarmEvent
from app.alarm.models.alarm_extension import AlarmExtension
from app.services.bus import PointBus, Subscription
from config import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class _Reading:
    point_id: int  # points.id
    value: Any
    ok: bool  # False when the read failed (the poller sends value None then)
    time: datetime  # timezone-aware


@dataclass(slots=True)
class _Transition:
    rule: Rule
    before: Snapshot  # to roll the in-memory rule back if saving fails
    new_state: str
    update: _Reading


def _readings(batch: dict[str, Any]) -> list[_Reading]:
    """Turn a bus batch ({"12": {"value", "quality", "time"}}) into readings."""
    readings: list[_Reading] = []
    for key, entry in batch.items():
        # {"alarm": true} notices (including our own) have no time: not a reading
        if not isinstance(entry, dict) or "time" not in entry:
            continue
        try:
            # The poller publishes "quality"; the SSE snapshot calls it "status"
            quality = entry.get("quality", entry.get("status"))
            when = datetime.fromisoformat(entry["time"])
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            readings.append(
                _Reading(int(key), entry.get("value"), quality == "OK", when)
            )
        except (KeyError, ValueError, TypeError, AttributeError):
            logger.warning("Ignoring malformed point update %r: %r", key, entry)
    return readings


class AlarmEngine:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._rules: dict[int, list[Rule]] = {}  # points.id -> rules
        # on_updates and reload both touch the rules, so they take turns
        self._lock = asyncio.Lock()
        self._bus: PointBus | None = None
        self._sub: Subscription | None = None
        self._task: asyncio.Task | None = None

    # ---- lifecycle -----------------------------------------------------------

    async def start(self, bus: PointBus) -> None:
        # Subscribe first, with no points yet, so nothing published while the
        # rules load is missed. reload() fills in the real point IDs.
        self._bus = bus
        self._sub = bus.subscribe(set())
        await self.reload()
        self._task = asyncio.create_task(self._consume(self._sub), name="alarm-engine")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._sub is not None:
            self._sub.close()
            self._sub = None

    async def _consume(self, sub: Subscription) -> None:
        while True:
            batch = await sub.next()
            try:
                await self.on_updates(_readings(batch))
            except Exception:  # one bad batch must not kill the engine
                logger.exception("Alarm evaluation failed")

    async def reload(self) -> None:
        """Re-read enabled alarm extensions. A countdown in progress survives
        unless the alarm's limits, delay or alarm_state changed."""
        async with self._lock:
            async with self._session_factory() as session:
                rows = (
                    await session.scalars(
                        select(AlarmExtension).where(AlarmExtension.enabled.is_(True))
                    )
                ).all()
                fresh = [Rule.from_row(row) for row in rows]

            previous = {r.id: r for rules in self._rules.values() for r in rules}
            previous_points = set(self._rules)
            grouped: dict[int, list[Rule]] = defaultdict(list)
            for rule in fresh:
                old = previous.get(rule.id)
                if old is not None and old.same_config(rule):
                    rule.pending_since = old.pending_since
                grouped[rule.point_id].append(rule)
            self._rules = dict(grouped)

            # Only receive updates for points that have alarms
            if self._sub is not None:
                self._sub.ids = set(self._rules)

            # Points that lost their last alarm must be cleared on screen too
            self._announce(previous_points | set(self._rules))
        logger.info("Alarm engine loaded %d rule(s)", len(fresh))

    def _announce(self, point_ids: set[int]) -> None:
        """Tell browser graphics whether each point currently has an alarm in ALARM."""
        if self._bus is None or not point_ids:
            return
        self._bus.publish(
            {
                pid: {"alarm": any(r.state == ALARM for r in self._rules.get(pid, ()))}
                for pid in point_ids
            }
        )

    # ---- point updates ---------------------------------------------------------

    async def on_updates(self, updates: Sequence[_Reading]) -> None:
        async with self._lock:
            transitions: list[_Transition] = []
            for reading in updates:
                for rule in self._rules.get(reading.point_id, ()):
                    before = rule.snapshot()
                    # A failed read cannot be judged: the evaluator keeps the state
                    abnormal = is_abnormal(rule, reading.value) if reading.ok else None
                    new_state = step(rule, abnormal, reading.time)
                    if new_state is not None:
                        transitions.append(
                            _Transition(rule, before, new_state, reading)
                        )

            if transitions:
                await self._persist(transitions)

    async def _persist(self, transitions: list[_Transition]) -> None:
        try:
            async with self._session_factory() as session, session.begin():
                for t in transitions:
                    session.add(
                        AlarmEvent(
                            extension_id=t.rule.id,
                            point_id=t.rule.point_id,
                            state=t.new_state,
                            value=t.update.value,
                            message=describe(t.rule, t.update.value, t.new_state),
                            time=t.update.time,
                        )
                    )
                    await session.execute(
                        update(AlarmExtension).where(AlarmExtension.id == t.rule.id)
                        # updated_at is passed through so a state change does not
                        # look like a configuration edit
                        .values(
                            state=t.new_state,
                            state_since=t.update.time,
                            updated_at=AlarmExtension.updated_at,
                        )
                    )
        except Exception:
            # Nothing was saved, so undo the in-memory change. The next reading
            # re-detects the condition and tries again (its countdown restarts).
            logger.exception("Could not save alarm transitions; rolling back in memory")
            for t in transitions:
                t.rule.restore(t.before)
            return

        # Saved: now tell any open graphics
        self._announce({t.rule.point_id for t in transitions})

        for t in transitions:
            level = logger.warning if t.new_state == ALARM else logger.info
            level(
                "Alarm %s on point %s: %s",
                t.new_state.upper(),
                t.rule.point_id,
                describe(t.rule, t.update.value, t.new_state),
            )
