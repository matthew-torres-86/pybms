"""
Server-Sent Events endpoint that streams live point values to browser graphics.

  GET /api/stream/points?ids=1,2,3

Events:
  event: snapshot   data: {"points": {id: {value, text, status, time, alarm}}, "unknown": [ids]}
  event: update     data: {"points": {id: {...}}}

`text` is the point's state text for its value (config["state_text"]), or null.

An update entry carries only what changed: from the poller {value, text, quality, time},
from the alarm engine {alarm}. The two are merged per point on the bus, so one
update may hold either or both. `alarm` is true while any enabled alarm on the
point is in the ALARM state.

A ": keepalive" comment goes out every 15 s so proxies do not close an idle
stream. The browser's EventSource reconnects by itself, and every reconnect
starts with a fresh snapshot, so nothing needs replaying.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.db.crud.alarms import alarmed_point_ids
from app.db.crud.points import get_points_by_point_ids

# from app.auth import get_current_user  # adjust: import it from wherever your other routes do
from app.db.engine import AsyncSessionLocal  # your session factory
from app.db.models.point import Point
from app.point.state_text import state_label
from app.services.bus import PointBus

router = APIRouter(prefix="/api")

MAX_IDS = 500
KEEPALIVE_S = 15.0
from config.logging_config import get_logger

logger = get_logger(__name__)


def _entry(point: Point, alarm: bool) -> dict[str, Any]:
    good = point.status == "OK"
    value = point.present_value if good else None
    return {
        "value": value,
        # The words to show for this value ("Running"), or null to show the value itself
        "text": state_label(point.config, value),
        "status": point.status,
        "time": point.value_updated_at.isoformat() if point.value_updated_at else None,
        "alarm": alarm,
    }


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _events(bus: PointBus, wanted: set[int]) -> AsyncIterator[str]:
    # Subscribe BEFORE reading the snapshot so an update in between is not lost.
    sub = bus.subscribe(wanted)
    try:
        yield "retry: 3000\n\n"  # browser reconnect delay in ms

        ids = [int(i) for i in wanted]
        async with AsyncSessionLocal() as db:
            rows = await get_points_by_point_ids(db, ids)
            alarmed = await alarmed_point_ids(db, ids)
        found = {p.id: _entry(p, p.id in alarmed) for p in rows}
        yield _sse(
            "snapshot", {"points": found, "unknown": sorted(wanted - found.keys())}
        )

        while True:
            try:
                batch = await asyncio.wait_for(sub.next(), timeout=KEEPALIVE_S)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            yield _sse("update", {"points": batch})
    finally:
        # Runs when the client disconnects (Starlette cancels the generator)
        sub.close()


@router.get("/stream/points")
async def stream_points(
    request: Request,
    ids: str = Query(..., description="Comma-separated point IDs"),
    # user=Depends(get_current_user),  # an ordinary HTTP dependency, so auth just works
) -> StreamingResponse:
    try:
        wanted = {int(i) for i in ids.split(",") if i.strip()}  # "01" becomes "1"
    except ValueError:
        raise HTTPException(status_code=422, detail="Point IDs must be numbers")
    if not wanted or len(wanted) > MAX_IDS:
        raise HTTPException(status_code=422, detail=f"Provide 1 to {MAX_IDS} point IDs")

    return StreamingResponse(
        _events(request.app.state.bus, wanted),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # stop nginx buffering the stream
        },
    )
