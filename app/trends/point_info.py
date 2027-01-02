"""
What the Trend window needs to know about a point to draw its chart: its name and units,
and for an on/off or multistate point, the words for its states ("Stopped" / "Running").

The point menu does not give this for a point the user cannot write (it sends kind and
states as null then), and a run-status sensor is just that. So the trend answer carries it.

Standard library only, apart from state_text.
"""

from __future__ import annotations

from typing import Any

from app.point.state_text import state_options


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def point_info(point: Any) -> dict[str, Any]:
    """{label, units, kind, states} for a point row; all None if there is no such point."""
    if point is None:
        return {"label": None, "units": None, "kind": None, "states": None}
    kind = _text(getattr(point, "kind", None))
    kind = kind.lower() if kind else None
    config = getattr(point, "config", None)
    return {
        "label": _text(getattr(point, "name", None)),
        "units": _text(getattr(point, "units", None)),
        "kind": kind,
        "states": state_options(config if isinstance(config, dict) else {}, kind),
    }
