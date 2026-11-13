"""WebSocket handlers for real-time BACnet data binding."""

import asyncio
import json
from datetime import datetime
from typing import Dict, Set, Optional

from fastapi import WebSocket, WebSocketDisconnect, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.db.models import User
from app.db.engine import get_db
from config import get_logger

logger = get_logger(__name__)


class GraphicsWebSocketManager:
    """Manages WebSocket connections for real-time graphics data binding."""

    def __init__(self):
        # Active connections: {graphic_id: {websocket: set(subscribed_point_ids)}}
        self.active_connections: Dict[int, Dict[WebSocket, Set[str]]] = {}
        self.lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, graphic_id: int):
        """Accept a WebSocket connection for a graphic."""
        await websocket.accept()
        
        async with self.lock:
            if graphic_id not in self.active_connections:
                self.active_connections[graphic_id] = {}
            
            self.active_connections[graphic_id][websocket] = set()
            logger.info(f"Client connected to graphic {graphic_id}")

    async def disconnect(self, websocket: WebSocket, graphic_id: int):
        """Remove a WebSocket connection."""
        async with self.lock:
            if graphic_id in self.active_connections:
                self.active_connections[graphic_id].pop(websocket, None)
                if not self.active_connections[graphic_id]:
                    del self.active_connections[graphic_id]
                logger.info(f"Client disconnected from graphic {graphic_id}")

    async def subscribe_point(self, websocket: WebSocket, graphic_id: int, point_id: str):
        """Subscribe to updates for a specific point."""
        async with self.lock:
            if graphic_id in self.active_connections and websocket in self.active_connections[graphic_id]:
                self.active_connections[graphic_id][websocket].add(point_id)
                logger.info(f"Client subscribed to point {point_id} on graphic {graphic_id}")

    async def unsubscribe_point(self, websocket: WebSocket, graphic_id: int, point_id: str):
        """Unsubscribe from a point."""
        async with self.lock:
            if graphic_id in self.active_connections and websocket in self.active_connections[graphic_id]:
                self.active_connections[graphic_id][websocket].discard(point_id)

    async def broadcast_point_update(self, graphic_id: int, point_id: str, value: float | bool | str, timestamp: datetime = None):
        """Broadcast a point value update to all subscribed clients on a graphic or all graphics if graphic_id=0."""
        if not timestamp:
            timestamp = datetime.utcnow()
        
        message = {
            "type": "point_update",
            "point_id": point_id,
            "value": value if not isinstance(value, bool) else value,
            "timestamp": timestamp.isoformat(),
        }
        
        disconnected = []
        async with self.lock:
            if graphic_id == 0:
                # Broadcast to all graphics
                for gid, connections in self.active_connections.items():
                    for websocket, subscriptions in connections.items():
                        if point_id in subscriptions:
                            try:
                                await websocket.send_json(message)
                            except Exception as e:
                                logger.warning(f"Failed to send to client: {e}")
                                disconnected.append((websocket, gid))
            else:
                # Broadcast to specific graphic
                if graphic_id not in self.active_connections:
                    return
                
                for websocket, subscriptions in self.active_connections[graphic_id].items():
                    # Only send if client subscribed to this point
                    if point_id in subscriptions:
                        try:
                            await websocket.send_json(message)
                        except Exception as e:
                            logger.warning(f"Failed to send to client: {e}")
                            disconnected.append((websocket, graphic_id))
        
        # Clean up disconnected clients
        for ws, gid in disconnected:
            await self.disconnect(ws, gid)

    async def broadcast_to_graphic(self, graphic_id: int, message: dict):
        """Broadcast a message to all clients on a graphic."""
        disconnected = []
        async with self.lock:
            if graphic_id not in self.active_connections:
                return
            
            for websocket in self.active_connections[graphic_id].keys():
                try:
                    await websocket.send_json(message)
                except Exception as e:
                    logger.warning(f"Failed to send to client: {e}")
                    disconnected.append((websocket, graphic_id))
        
        # Clean up disconnected clients
        for ws, gid in disconnected:
            await self.disconnect(ws, gid)

    def get_connection_count(self, graphic_id: int) -> int:
        """Get number of active connections for a graphic."""
        return len(self.active_connections.get(graphic_id, {}))


# Global WebSocket manager instance
ws_manager = GraphicsWebSocketManager()


__all__ = ["GraphicsWebSocketManager", "ws_manager"]
