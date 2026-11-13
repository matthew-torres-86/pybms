"""
COV (Change of Value) subscription manager for real-time point updates.
"""

import asyncio
from collections import defaultdict
from datetime import datetime
from typing import Callable, Optional

from config import get_logger

logger = get_logger(__name__)


class COVManager:
    """Manages BACnet COV subscriptions and WebSocket distribution."""

    def __init__(self):
        # Queue for COV updates
        self.queue: asyncio.Queue = asyncio.Queue()

        # Maps point_id → set of WebSocket objects
        self._listeners: dict[str, set] = defaultdict(set)

        # Maps point_id → subscription handle
        self._subscriptions: dict[str, Optional[object]] = {}

        # COV update counter
        self._update_count = 0

    def subscribe(
        self,
        point_id: str,
        callback: Optional[Callable] = None,
        lifetime: int = 300,
    ) -> None:
        """Register a COV subscription for a point."""
        if point_id in self._subscriptions:
            logger.debug(f"COV already subscribed to {point_id}")
            return

        logger.info(f"Subscribing to COV for {point_id} (lifetime={lifetime}s)")

        # Store subscription (in real impl, this would be a BAC0 subscription handle)
        self._subscriptions[point_id] = callback

    def unsubscribe(self, point_id: str) -> None:
        """Unregister a COV subscription."""
        if point_id in self._subscriptions:
            del self._subscriptions[point_id]
            logger.info(f"Unsubscribed from COV for {point_id}")

    def add_ws_listener(self, ws: object, point_ids: list[str]) -> None:
        """Register a WebSocket to receive updates for points."""
        for point_id in point_ids:
            self._listeners[point_id].add(ws)
            # Auto-subscribe to COV
            self.subscribe(point_id)
        logger.debug(f"Added WS listener for {len(point_ids)} points")

    def remove_ws_listener(self, ws: object) -> None:
        """Unregister a WebSocket from all points."""
        for point_ids in self._listeners.values():
            point_ids.discard(ws)
        logger.debug("Removed WS listener")

    async def dispatch_update(
        self,
        point_id: str,
        value: Optional[float | bool | str],
        units: Optional[str] = None,
    ) -> None:
        """Dispatch a COV update to the queue."""
        update = {
            "type": "value_update",
            "point_id": point_id,
            "value": value,
            "units": units,
            "timestamp": datetime.utcnow().isoformat(),
        }
        await self.queue.put(update)
        self._update_count += 1

    async def dispatch_loop(self) -> None:
        """Background task: pull from queue and fan out to WebSockets."""
        logger.info("Starting COV dispatch loop")
        try:
            while True:
                try:
                    update = await asyncio.wait_for(self.queue.get(), timeout=60)
                    point_id = update["point_id"]
                    dead_sockets = set()

                    for ws in self._listeners.get(point_id, set()):
                        try:
                            # Try to send (will fail silently for disconnected sockets)
                            if hasattr(ws, "send_json"):
                                await ws.send_json(update)
                        except Exception as e:
                            logger.debug(f"Failed to send to WS: {e}")
                            dead_sockets.add(ws)

                    # Clean up dead sockets
                    for ws in dead_sockets:
                        self.remove_ws_listener(ws)

                except asyncio.TimeoutError:
                    # Periodic check - normal
                    pass

        except asyncio.CancelledError:
            logger.info("COV dispatch loop cancelled")
        except Exception as e:
            logger.error(f"COV dispatch loop error: {e}")

    @property
    def subscription_count(self) -> int:
        """Get number of active COV subscriptions."""
        return len(self._subscriptions)

    @property
    def listener_count(self) -> int:
        """Get number of active WebSocket listeners."""
        return sum(len(listeners) for listeners in self._listeners.values())

    @property
    def update_count(self) -> int:
        """Get total number of COV updates sent."""
        return self._update_count
