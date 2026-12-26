"""
Alarm rule logic. Pure Python: no database, no framework, no clock.

Every function takes the time as an argument, so behavior is deterministic and
testable (see tests/alarm/test_evaluator.py).

Delay semantics (the same in both directions):

  NORMAL -> ALARM   the value must be out of limits (numeric) or equal to
                    alarm_state (boolean) continuously for `delay_s`
  ALARM  -> NORMAL  the value must be back in limits / not equal to alarm_state
                    continuously for `delay_s`

If the value flips back before the delay elapses, the timer is discarded and
starts again the next time it leaves the current state.

A reading that cannot be judged (failed read, wrong data type) neither starts
nor advances a timer: it cancels any pending timer and leaves the state alone.
Time spent unobserved never counts toward a delay.

Transitions are evaluated when a value arrives, so with a 10 s poll interval a
30 s delay fires on the first reading at or after 30 s.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

NORMAL = "NORMAL"
ALARM = "ALARM"

NUMERIC = "NUMERIC"
BOOLEAN = "BOOLEAN"

_TRUE_WORDS = {"active", "on", "true", "1", "yes", "running"}
_FALSE_WORDS = {"inactive", "off", "false", "0", "no", "stopped"}

Snapshot = tuple[str, "datetime | None", "datetime | None"]


@dataclass(slots=True)
class Rule:
    """In-memory copy of one alarm extension plus its running timer."""

    id: int
    point_id: int
    kind: str  # NUMERIC | BOOLEAN
    delay_s: float
    low: float | None = None
    high: float | None = None
    alarm_state: bool | None = None
    state: str = NORMAL
    state_since: datetime | None = None
    # When the value was first seen disagreeing with `state`; None = no timer running
    pending_since: datetime | None = None

    @classmethod
    def from_row(cls, row: Any) -> Rule:
        """Build from an AlarmExtension row (duck-typed, so this module needs no ORM import)."""
        return cls(
            id=row.id,
            point_id=row.point_id,
            kind=row.kind,
            delay_s=float(row.delay_s or 0.0),
            low=getattr(row, "low_limit", None),
            high=getattr(row, "high_limit", None),
            alarm_state=getattr(row, "alarm_state", None),
            state=row.state or NORMAL,
            state_since=row.state_since,
        )

    def same_config(self, other: Rule) -> bool:
        return (
            self.kind == other.kind
            and self.delay_s == other.delay_s
            and self.low == other.low
            and self.high == other.high
            and self.alarm_state == other.alarm_state
        )

    def snapshot(self) -> Snapshot:
        return (self.state, self.state_since, self.pending_since)

    def restore(self, snapshot: Snapshot) -> None:
        self.state, self.state_since, self.pending_since = snapshot


def as_number(value: Any) -> float | None:
    """A real number, or None. Booleans are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return None if math.isnan(number) else number


def as_bool(value: Any) -> bool | None:
    """True/False for anything that clearly means on or off, otherwise None."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return None if (isinstance(value, float) and math.isnan(value)) else value != 0
    if isinstance(value, str):
        word = value.strip().lower()
        if word in _TRUE_WORDS:
            return True
        if word in _FALSE_WORDS:
            return False
    return None


def is_abnormal(rule: Rule, value: Any) -> bool | None:
    """
    Does this value violate the rule right now?
    True / False, or None when the value cannot be judged.
    A numeric value exactly equal to a limit is NOT out of limits.
    """
    if rule.kind == NUMERIC:
        number = as_number(value)
        if number is None:
            return None
        below = rule.low is not None and number < rule.low
        above = rule.high is not None and number > rule.high
        return below or above

    state = as_bool(value)
    if state is None:
        return None
    return state == rule.alarm_state


def step(rule: Rule, abnormal: bool | None, now: datetime) -> str | None:
    """
    Advance the delay state machine by one reading.
    Mutates `rule`. Returns the NEW state if a transition just happened, else None.
    """
    if abnormal is None:  # unobservable: cancel the timer, keep the state
        rule.pending_since = None
        return None

    target = ALARM if abnormal else NORMAL
    if target == rule.state:  # the value agrees with the current state
        rule.pending_since = None
        return None

    if rule.pending_since is None:
        rule.pending_since = now
    if (now - rule.pending_since).total_seconds() >= rule.delay_s:
        rule.state = target
        rule.state_since = now
        rule.pending_since = None
        return target
    return None


def describe(rule: Rule, value: Any, new_state: str) -> str:
    """Short human-readable reason for an event."""
    if rule.kind == NUMERIC:
        number = as_number(value)
        shown = f"{number:g}" if number is not None else str(value)
        if new_state == NORMAL:
            return f"Returned to normal ({shown})"
        if number is not None and rule.low is not None and number < rule.low:
            return f"{shown} is below the low limit of {rule.low:g}"
        if rule.high is not None:
            return f"{shown} is above the high limit of {rule.high:g}"
        return f"{shown} is out of limits"

    word = "active" if rule.alarm_state else "inactive"
    if new_state == NORMAL:
        return f"Returned to normal (no longer {word})"
    return f"Point is {word}"
