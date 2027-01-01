"""
State text: the words a point shows instead of a raw value ("Running" instead
of "On" or 1). Pure Python, standard library only.

A point's config holds `state_text` in the shape

  A dict, to say exactly which value gets which words
      boolean   {"0": "Stopped", "1": "Running"}
      enum      {"1": "Off", "2": "Low", "3": "High"}

Whether a value is boolean or an enum state is judged from the value itself:
true/false is boolean, a whole number is an enum state. (A boolean point that
reports 0 and 1 as numbers needs the dict form, since a list would read 1 as
"the first state".)

Nothing here ever raises on odd data. A value with no matching text, a missing
`state_text`, or a malformed one all give None, and the caller shows the plain
value instead.
"""

from __future__ import annotations

import math
from typing import Any


def _clean(text: Any) -> str | None:
    return text.strip() or None if isinstance(text, str) else None


def _whole_number(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and (not math.isfinite(value) or value != int(value)):
        return None
    return int(value)


def _table(config: Any) -> Any:
    return config.get("state_text") if isinstance(config, dict) else None


def _lookup(table: dict, keys: list[str] | tuple[str, ...]) -> str | None:
    lowered = {str(key).strip().lower(): text for key, text in table.items()}
    for key in keys:
        text = _clean(lowered.get(key))
        if text:
            return text
    return None


def state_label(config: Any, value: Any) -> str | None:
    """The state text for `value`, or None if the point has none for it."""
    table = _table(config)
    if table is None or value is None:
        return None

    if isinstance(value, bool):
        if isinstance(table, (list, tuple)):
            return _clean(table[1 if value else 0]) if len(table) == 2 else None
        return None

    number = _whole_number(value)
    if number is None:
        return None
    if isinstance(table, (list, tuple)):
        return _clean(table[number - 1]) if 1 <= number <= len(table) else None
    if isinstance(table, dict):
        keys = [str(number)]
        if number in (0, 1):  # a boolean point that reports numbers
            keys.append("true" if number == 1 else "false")
        return _lookup(table, keys)
    return None


def state_options(config: Any, kind: str | None) -> list[dict[str, Any]] | None:
    """
    The choices to offer when writing, as [{"value": ..., "text": ...}], or None
    when the point has no usable state text (the form then uses a plain number
    or On/Off).

      binary      always two choices, false then true
      multistate  every state that has text, in order, from state 1 up
    """
    table = _table(config)
    if table is None:
        return None

    if kind == "binary":
        off, on = state_label(config, False), state_label(config, True)
        if off is None and on is None:
            return None
        return [
            {"value": False, "text": off or "Off"},
            {"value": True, "text": on or "On"},
        ]

    if kind == "multistate":
        if isinstance(table, (list, tuple)):
            pairs = list(enumerate(table, start=1))
        elif isinstance(table, dict):
            pairs = []
            for key, text in table.items():
                key = str(key).strip()
                if key.isdigit():
                    pairs.append((int(key), text))
        else:
            return None
        options = [
            {"value": state, "text": text}
            for state, raw in sorted(pairs, key=lambda pair: pair[0])
            if state >= 1 and (text := _clean(raw))
        ]
        return options or None

    return None
