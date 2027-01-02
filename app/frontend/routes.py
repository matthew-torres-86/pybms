"""
The app's pages: Home, Devices, Points, Alarms, Graphics, and sign-out.

Every page needs a signed-in user. When there is none, get_current_user answers 401,
and the handler installed by register_frontend (setup.py) sends a browser to /login
instead of showing it an error.

The routes only fetch and hand over: queries.py reads, views.py decides what to show,
the templates display it.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user  # adjust to wherever your dependency lives
from app.auth.dependencies import (
    can_discover_devices,
    can_discover_points,
    can_edit_devices,
)
from app.db.engine import get_db  # adjust likewise
from app.frontend import queries, views
from app.frontend.templating import render
from app.graphics import graphics_routes
from app.point.state_text import state_label

router = APIRouter(include_in_schema=False)  # pages, not API documentation

LOGOUT_ACTION = "/logout"
ALARMS_ON_HOME = 5
EVENTS_SHOWN = 100


async def page_user(user=Depends(get_current_user)):
    """The signed-in user. No user, whatever get_current_user does about it, is a 401."""
    if not user:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


def _page(html: str) -> HTMLResponse:
    # These show live values and who is signed in: never keep a copy (or show one from the Back button after signing out)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


async def _frame(
    db: AsyncSession, user: Any, current_page: str, now: datetime
) -> dict[str, Any]:
    """What every page needs: the navigation, the alarm count beside it, and who is signed in."""
    return {
        "nav": views.NAV,
        "current_page": current_page,
        "alarm_count": await queries.count_active_alarms(db),
        "me": views.user_summary(user, graphics_routes.can_edit_graphics(user)),
        "logout_action": LOGOUT_ACTION,
        "generated": views.clock(now),
    }


async def _point_names(db: AsyncSession, point_ids: list[int]) -> dict[int, str]:
    found = await queries.points_by_id(db, point_ids)
    return {
        point_id: views.point_label(
            point_id, getattr(found.get(point_id), "name", None)
        )
        for point_id in set(point_ids)
    }


def _device_filter(text: str) -> int | None:
    """?device= is a number, or empty for "all devices". Anything else is treated as empty."""
    text = text.strip()
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 18 else None


# ---- pages ---------------------------------------------------------------------------


@router.get("/")
async def home(user=Depends(page_user), db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    devices = [
        views.device_row(d, n, now)
        for d, n in await queries.devices_with_point_counts(db)
    ]
    active = list(await queries.active_alarms(db))
    shown = active[:ALARMS_ON_HOME]
    names = await _point_names(db, [a.point_id for a in shown])
    graphics = await asyncio.to_thread(graphics_routes.graphic_index)

    return _page(
        render(
            "home.html",
            **await _frame(db, user, "home", now),
            totals={
                "devices": len(devices),
                "online": sum(1 for d in devices if d["health"] == "ok"),
                "points": await queries.count_points(db),
                "alarms": len(active),
                "graphics": len(graphics),
            },
            alarms=[views.alarm_row(a, names[a.point_id], now) for a in shown],
        )
    )


@router.get("/devices")
async def devices_page(
    q: str = Query("", max_length=100),
    user=Depends(page_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    rows = [
        views.device_row(d, n, now)
        for d, n in await queries.devices_with_point_counts(db)
    ]
    return _page(
        render(
            "devices.html",
            **await _frame(db, user, "devices", now),
            rows=views.filter_devices(rows, q),
            total=len(rows),
            q=q.strip(),
            can_discover=can_discover_devices(
                user
            ),  # only the buttons: the API checks the role itself
            can_edit_devices=can_edit_devices(user),
        )
    )


@router.get("/points")
async def points_page(
    q: str = Query("", max_length=100),
    device: str = Query(
        "", max_length=20
    ),  # text, so that "" (all devices) is not an error
    page: str = Query("1", max_length=10),
    user=Depends(page_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    q = q.strip()
    device_id = _device_filter(device)
    wanted = views.clean_page(page)

    rows, total = await queries.find_points(
        db, q, device_id, views.PAGE_SIZE, (wanted - 1) * views.PAGE_SIZE
    )
    current = views.paginate(total, wanted)
    if current.number != wanted:  # a page past the end: show the last one instead
        rows, total = await queries.find_points(
            db, q, device_id, current.size, current.offset
        )

    device_names = await queries.device_names(db)
    can_discover = can_discover_points(
        user
    )  # only the button: the API checks the role itself
    discover_devices = (
        views.discover_point_devices(await queries.devices_with_point_counts(db))
        if can_discover
        else []
    )
    in_alarm = await queries.alarmed(db, [p.id for p in rows])
    table = [
        views.point_row(
            p,
            device_names.get(p.device_id),
            p.id in in_alarm,
            state_label(
                getattr(p, "config", None) or {}, getattr(p, "present_value", None)
            ),
            now,
        )
        for p in rows
    ]
    return _page(
        render(
            "points.html",
            **await _frame(db, user, "points", now),
            rows=table,
            page=current,
            pager_items=views.pager_items(
                current, "/points", {"q": q, "device": device_id}
            ),
            q=q,
            device_id=device_id,
            devices=[{"id": i, "name": n} for i, n in device_names.items()],
            filtered=bool(q) or device_id is not None,
            can_discover_points=can_discover,
            discover_points_devices=views.json_for_attribute(discover_devices),
        )
    )


@router.get("/alarms")
async def alarms_page(user=Depends(page_user), db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    active = list(await queries.active_alarms(db))
    events = list(await queries.recent_events(db, EVENTS_SHOWN))
    names = await _point_names(
        db, [a.point_id for a in active] + [e.point_id for e in events]
    )
    return _page(
        render(
            "alarms.html",
            **await _frame(db, user, "alarms", now),
            alarms=[views.alarm_row(a, names[a.point_id], now) for a in active],
            events=[views.event_row(e, names[e.point_id], now) for e in events],
        )
    )


@router.get("/graphics")
async def graphics_page(user=Depends(page_user), db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    index = await asyncio.to_thread(graphics_routes.graphic_index)
    return _page(
        render(
            "graphics.html",
            **await _frame(db, user, "graphics", now),
            groups=views.group_graphics(index),
            total=len(index),
        )
    )


# ---- signing out -------------------------------------------------------------------------


@router.post("/logout")
async def logout(request: Request):
    """Forget the session and go to the login page. POST, so a link on another site cannot sign you out."""
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
