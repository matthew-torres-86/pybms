"""
What the pages show, worked out from database rows.

Pure Python: no database, no web framework, no templates. The routes fetch rows
and hand them here; the templates only display what comes back. Everything is
read with getattr and a default, so a model that lacks an optional column (a
point with no `units`, a device with no `last_seen`) shows a dash and never
breaks a page.

Standard library only.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

PAGE_SIZE = 50
ONLINE_WITHIN_S = 120  # a device seen in the last 2 minutes is "online"
DASH = "—"

NAV = [
    {"key": "home", "label": "Home", "href": "/"},
    {"key": "devices", "label": "Devices", "href": "/devices"},
    {"key": "points", "label": "Points", "href": "/points"},
    {"key": "alarms", "label": "Alarms", "href": "/alarms"},
    {"key": "graphics", "label": "Graphics", "href": "/graphics"},
]

_PROTOCOLS = {
    "bacnet": "BACnet/IP",
    "bacnet-ip": "BACnet/IP",
    "bacnetip": "BACnet/IP",
    "mqtt": "MQTT",
    "modbus": "Modbus",
}


def _get(obj: Any, name: str, default: Any = None) -> Any:
    return getattr(obj, name, default)


def _aware(when: datetime | None) -> datetime | None:
    if when is not None and when.tzinfo is None:
        return when.replace(tzinfo=timezone.utc)
    return when


# ---- times ---------------------------------------------------------------------------


def relative_time(when: datetime | None, now: datetime) -> str:
    """ "5 min ago", "3 h ago", "2 d ago"; a date once it is older than about two months."""
    when = _aware(when)
    if when is None:
        return DASH
    seconds = (now - when).total_seconds()
    if seconds < 45:  # also covers a clock a little ahead of ours
        return "just now"
    if seconds < 3600:
        return f"{max(1, int(seconds // 60))} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    if seconds < 60 * 86400:
        return f"{int(seconds // 86400)} d ago"
    return when.strftime("%Y-%m-%d")


def when(value: datetime | None, now: datetime) -> dict[str, str | None]:
    """A time as the templates show it: relative text, with the exact time as a tooltip."""
    value = _aware(value)
    return {
        "text": relative_time(value, now),
        "iso": value.isoformat(timespec="seconds") if value else None,
    }


def clock(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%H:%M:%S UTC")


def duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min" + (f" {rest} s" if rest else "")
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h" + (f" {minutes} min" if minutes else "")


# ---- values ---------------------------------------------------------------------------


def format_value(value: Any, text: str | None = None, decimals: int = 2) -> str:
    """A point's value the way the graphics show it: its state text if it has one, else On/Off or a tidy number."""
    if text:
        return text
    if value is None:
        return DASH
    if isinstance(value, bool):
        return "On" if value else "Off"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return DASH
        shown = f"{value:,.{decimals}f}"
        return shown.rstrip("0").rstrip(".") if "." in shown else shown
    return str(value)


def status_badge(status: Any) -> tuple[str, str]:
    """(badge kind, label) for a point's read status."""
    if status is None:
        return ("muted", "Not read")
    return ("ok", "OK") if str(status).upper() == "OK" else ("alarm", "Fault")


def point_label(point_id: Any, name: Any) -> str:
    return name if isinstance(name, str) and name.strip() else f"Point {point_id}"


# ---- devices ---------------------------------------------------------------------------


def protocol_name(protocol: Any) -> str:
    raw = str(_get(protocol, "value", protocol) or "").strip()
    return _PROTOCOLS.get(raw.lower(), raw.replace("-", " ").title() or DASH)


def device_location(config: Any) -> str:
    """Where a device lives: address:port, or host:port."""
    if not isinstance(config, dict):
        return ""
    host = config.get("address") or config.get("host")
    if not host:
        return ""
    port = config.get("port")
    return f"{host}:{port}" if port else str(host)


def device_detail(config: Any) -> str:
    if not isinstance(config, dict):
        return ""
    parts = []
    if config.get("instance") is not None:
        parts.append(f"Instance {config['instance']}")
    if config.get("unit_id") is not None:
        parts.append(f"Unit {config['unit_id']}")
    network = config.get("network_number", config.get("network"))
    if network:
        parts.append(f"Network {network}")
    if config.get("base_topic"):
        parts.append(str(config["base_topic"]))
    return " · ".join(parts)


def device_health(
    enabled: bool, last_seen: datetime | None, now: datetime
) -> tuple[str, str]:
    """(kind, label): ok/Online, alarm/Offline, muted/Never seen or Disabled."""
    if not enabled:
        return ("muted", "Disabled")
    last_seen = _aware(last_seen)
    if last_seen is None:
        return ("muted", "Never seen")
    if (now - last_seen).total_seconds() <= ONLINE_WITHIN_S:
        return ("ok", "Online")
    return ("alarm", "Offline")


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def device_edit_fields(device: Any) -> dict[str, Any]:
    """What the Edit window starts from, as plain text, so the page can hand it over as attributes.
    Only a BACnet device has an address, port and network number to change."""
    config = _get(device, "config")
    config = config if isinstance(config, dict) else {}
    protocol = protocol_name(_get(device, "protocol"))
    bacnet = protocol == "BACnet/IP"
    return {
        "id": _get(device, "id"),
        "name": _text(_get(device, "name")),
        "description": _text(_get(device, "description")),
        "enabled": bool(_get(device, "enabled", True)),
        "protocol": protocol,
        "bacnet": bacnet,
        "address": _text(config.get("address")) if bacnet else "",
        "port": _text(config.get("port")) if bacnet else "",
        "network": (
            _text(config.get("network_number", config.get("network"))) if bacnet else ""
        ),
        "instance": _text(config.get("instance")) if bacnet else "",
        "vendor": _text(config.get("vendor_name")) if bacnet else "",
    }


POINT_DEVICE_KEY = "id"


def _whole_number(text: str) -> int | None:
    return int(text) if text.isdigit() else None


def discover_point_devices(pairs: Any) -> list[dict[str, Any]]:
    """The devices the Discover points window can search: the BACnet ones that have an instance, each with
    the number the API uses for it (`key`) and how many points the database already holds for it.
    (device_edit_fields gives only a BACnet device an instance, so any other kind has none and is skipped.)
    """
    found = []
    for device, count in pairs:
        fields = device_edit_fields(device)
        instance = _whole_number(fields["instance"])
        if instance is None:
            continue
        found.append(
            {
                "id": fields["id"],
                "name": fields["name"] or f"Device {fields['id']}",
                "instance": instance,
                "key": instance if POINT_DEVICE_KEY == "instance" else fields["id"],
                "points": int(count or 0),
            }
        )
    return found


def json_for_attribute(value: Any) -> str:
    """JSON for a data-* attribute. The template escapes it, so quotes and markup inside are safe."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def device_row(device: Any, point_count: int, now: datetime) -> dict[str, Any]:
    enabled = bool(_get(device, "enabled", True))
    last_seen = _get(device, "last_seen")
    kind, label = device_health(enabled, last_seen, now)
    config = _get(device, "config")
    return {
        "id": _get(device, "id"),
        "name": _get(device, "name") or f"Device {_get(device, 'id')}",
        "description": _get(device, "description") or "",
        "protocol": protocol_name(_get(device, "protocol")),
        "location": device_location(config),
        "detail": device_detail(config),
        "points": point_count,
        "health": kind,
        "health_label": label,
        "last_seen": when(last_seen, now),
        "edit": device_edit_fields(device),
    }


def filter_devices(rows: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    needle = query.strip().lower()
    if not needle:
        return rows
    return [
        row
        for row in rows
        if needle
        in " ".join(
            str(row[k])
            for k in ("name", "description", "protocol", "location", "detail")
        ).lower()
    ]


# ---- points ----------------------------------------------------------------------------


def point_row(
    point: Any, device_name: str | None, in_alarm: bool, text: str | None, now: datetime
) -> dict[str, Any]:
    kind, label = status_badge(_get(point, "status"))
    units = _get(point, "units")
    return {
        "id": _get(point, "id"),
        "name": point_label(_get(point, "id"), _get(point, "name")),
        "device": device_name or DASH,
        "device_id": _get(point, "device_id"),
        "value": format_value(_get(point, "present_value"), text),
        "units": units if isinstance(units, str) and units and not text else "",
        "status": kind,
        "status_label": label,
        "updated": when(_get(point, "value_updated_at"), now),
        "in_alarm": in_alarm,
        "writable": bool(_get(point, "writable", False)),
        "enabled": bool(_get(point, "enabled", True)),
    }


# ---- alarms ----------------------------------------------------------------------------


def describe_alarm(
    kind: str, low: Any, high: Any, alarm_state: Any, delay_s: Any
) -> str:
    """ "above 80 for 30 s", "below 60", "outside 60 to 80", "when active"."""
    if kind == "boolean":
        text = f"when {'active' if alarm_state else 'inactive'}"
    elif low is not None and high is not None:
        text = f"outside {low:g} to {high:g}"
    elif low is not None:
        text = f"below {low:g}"
    elif high is not None:
        text = f"above {high:g}"
    else:
        text = DASH
    return f"{text} for {duration(delay_s)}" if delay_s else text


def alarm_row(alarm: Any, point_name: str, now: datetime) -> dict[str, Any]:
    kind = _get(alarm, "kind", "")
    return {
        "id": _get(alarm, "id"),
        "point_id": _get(alarm, "point_id"),
        "point": point_name,
        "name": _get(alarm, "name") or "",
        "condition": describe_alarm(
            kind,
            _get(alarm, "low_limit"),
            _get(alarm, "high_limit"),
            _get(alarm, "alarm_state"),
            _get(alarm, "delay_s"),
        ),
        "since": when(_get(alarm, "state_since"), now),
    }


def event_row(event: Any, point_name: str, now: datetime) -> dict[str, Any]:
    in_alarm = _get(event, "state") == "alarm"
    return {
        "point_id": _get(event, "point_id"),
        "point": point_name,
        "state": "alarm" if in_alarm else "ok",
        "state_label": "Alarm" if in_alarm else "Back to normal",
        "message": _get(event, "message") or "",
        "value": format_value(_get(event, "value")),
        "time": when(_get(event, "time"), now),
    }


# ---- paging -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Page:
    number: int
    pages: int
    size: int
    total: int
    offset: int
    first: int  # the number of the first row shown (0 when there are none)
    last: int
    has_prev: bool
    has_next: bool


MAX_PAGE = 1_000_000  # keeps an absurd ?page= from becoming an absurd database offset


def clean_page(text: Any) -> int:
    try:
        return min(MAX_PAGE, max(1, int(str(text).strip())))
    except (TypeError, ValueError):
        return 1


def paginate(total: int, page: int, size: int = PAGE_SIZE) -> Page:
    pages = max(1, math.ceil(total / size))
    number = min(max(1, page), pages)
    offset = (number - 1) * size
    return Page(
        number=number,
        pages=pages,
        size=size,
        total=total,
        offset=offset,
        first=offset + 1 if total else 0,
        last=min(total, offset + size),
        has_prev=number > 1,
        has_next=number < pages,
    )


def page_url(path: str, params: dict[str, Any], page: int) -> str:
    """A link to `page` that keeps the filters in `params`."""
    query = {key: value for key, value in params.items() if value not in (None, "")}
    if page > 1:
        query["page"] = page
    return f"{path}?{urlencode(query)}" if query else path


def pager_items(page: Page, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """What the pager shows: Previous, 1 ... 4 5 [6] 7 8 ... 20, Next. Empty when there is one page."""
    if page.pages <= 1:
        return []
    shown = {1, page.pages, *range(page.number - 2, page.number + 3)}
    numbers = sorted(n for n in shown if 1 <= n <= page.pages)

    items: list[dict[str, Any]] = []
    if page.has_prev:
        items.append(
            {"label": "‹ Previous", "url": page_url(path, params, page.number - 1)}
        )
    previous = 0
    for number in numbers:
        if number - previous > 1:
            items.append({"gap": True})
        items.append(
            {
                "label": str(number),
                "url": page_url(path, params, number),
                "current": number == page.number,
            }
        )
        previous = number
    if page.has_next:
        items.append(
            {"label": "Next ›", "url": page_url(path, params, page.number + 1)}
        )
    return items


# ---- graphics ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GraphicGroup:
    folder: str  # "" for graphics at the top level
    items: list[dict[str, Any]]


def group_graphics(index: list[dict[str, Any]]) -> list[GraphicGroup]:
    """Group [{path, title, points}] by folder. Top-level graphics first, then folders A to Z."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for item in index:
        folder, _, name = item["path"].rpartition("/")
        groups.setdefault(folder, []).append({**item, "name": name})
    return [
        GraphicGroup(
            folder, sorted(groups[folder], key=lambda item: item["name"].lower())
        )
        for folder in sorted(groups, key=lambda f: (f != "", f.lower()))
    ]


# ---- the signed-in user ---------------------------------------------------------------


def user_summary(user: Any, can_edit: bool) -> dict[str, Any]:
    name = DASH
    for attribute in ("username", "email", "name", "id"):
        value = _get(user, attribute)
        if value:
            name = str(value)
            break
    role = _get(user, "role")
    role = _get(role, "value", role)
    return {"name": name, "role": str(role) if role else "", "can_edit": can_edit}
