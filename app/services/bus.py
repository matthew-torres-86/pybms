"""
In-process pub/sub for live point updates.

This is your existing PointBus and Subscription, moved out of
app/graphics/sse_routes.py so the poller, the SSE route and the alarm engine can
all import it without depending on a routes module.

The poller publishes {point.id: {"value", "quality", "time"}} after each
successful database write. Each consumer holds a Subscription for the point
IDs it cares about. Updates are COALESCED per subscriber (latest value per
point wins), so a slow consumer can never build an unbounded backlog.

Keys: publish() takes integer point IDs; a batch coming out of
Subscription.next() is keyed by str(id), because that is what the browser sees.
"""

from __future__ import annotations

import asyncio
from typing import Any

from config import get_logger

logger = get_logger(__name__)


class Subscription:
    def __init__(self, bus: PointBus, ids: set[int]) -> None:
        self._bus = bus
        # Public and re-assignable: the alarm engine replaces it when alarms change
        self.ids = ids
        self._pending: dict[str, Any] = {}
        self._event = asyncio.Event()

    def _offer(self, updates: dict[int, Any]) -> None:
        changed = {pid: v for pid, v in updates.items() if pid in self.ids}
        if changed:
            for pid, entry in changed.items():
                # Merge, don't replace: a value update from the poller and an
                # {"alarm": ...} notice from the alarm engine can arrive for the
                # same point before the consumer wakes, and both must survive.
                self._pending.setdefault(str(pid), {}).update(entry)
            self._event.set()

    async def next(self) -> dict[str, Any]:
        """Wait for the next batch of updates (latest value per point)."""
        while True:
            await self._event.wait()
            self._event.clear()
            if self._pending:
                batch, self._pending = self._pending, {}
                return batch

    def close(self) -> None:
        self._bus._subs.discard(self)


class PointBus:
    def __init__(self) -> None:
        self._subs: set[Subscription] = set()

    def subscribe(self, ids: set[int]) -> Subscription:
        sub = Subscription(self, ids)
        self._subs.add(sub)
        return sub

    def publish(self, updates: dict[int, Any]) -> None:
        # Synchronous on purpose: nothing awaits, so a publish can never block the poller.
        logger.debug(
            "publish: %d points -> %d subscribers", len(updates), len(self._subs)
        )
        for sub in tuple(self._subs):
            sub._offer(updates)

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)
