"""
When is a reading worth recording? This module decides, and nothing else.

A trend extension's `config` holds up to two settings:

    interval_s       record on a regular schedule: "300" is every 5 minutes
    cov_threshold    record whenever the value has moved this far from the last
                     recorded value (COV: change of value)

At least one is required; with both, either one triggers a record.

How they behave:

  * The first reading is always recorded, so a trend starts at once.
  * Interval records follow the clock, not the last record: with 5 minutes the
    first reading after 12:00, 12:05, 12:10 ... is recorded (the boundaries are
    multiples of the interval since 1970-01-01 00:00 UTC, so 5, 15 and 60 minutes
    line up with the clock in UTC). A slot with no readings, say while a device
    is offline, is simply left empty.
  * A COV record does not disturb that schedule.
  * COV measures from the last value RECORDED, not the last value seen, so a
    slow drift is still caught once it adds up to the threshold.
  * On/off and multistate points have no "distance": any change is recorded,
    whatever the threshold.
  * Only numbers are recorded. True/False are recorded as 1 and 0. Text and
    missing values are not trended.

Standard library only, so it is all tested without a database.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, NamedTuple

MIN_INTERVAL_S = 10  # the poller reads about every 10 s: a faster schedule would record nothing extra
MAX_INTERVAL_S = 7 * 86400

# For a settings screen to offer; any whole number of seconds in range is accepted.
INTERVAL_PRESETS: tuple[tuple[str, int], ...] = (
    ("1 minute", 60),
    ("5 minutes", 300),
    ("15 minutes", 900),
    ("30 minutes", 1800),
    ("1 hour", 3600),
    ("6 hours", 21600),
    ("24 hours", 86400),
)

DISCRETE_KINDS = frozenset(
    {"BOOLEAN", "ENUM"}
)  # Point.kind values where any change counts

_CONFIG_KEYS = frozenset({"interval_s", "cov_threshold"})
_RELATIVE_TOLERANCE = (
    1e-9  # so 1.1 -> 1.4 counts as a change of 0.3, despite floating point
)


# ---- the settings ------------------------------------------------------------------


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def normalize_config(raw: Any) -> dict[str, Any]:
    """Check a trend's config and return it tidy: only the settings that are set, interval_s as
    a whole number, cov_threshold as a float. ValueError, in plain words, if it is not acceptable.
    """
    if not isinstance(raw, dict):
        raise ValueError("A trend's config must be an object")
    unknown = sorted(str(key) for key in set(raw) - _CONFIG_KEYS)
    if unknown:
        raise ValueError(f"Unknown setting: {', '.join(unknown)}")

    config: dict[str, Any] = {}
    interval = raw.get("interval_s")
    if interval is not None:
        if (
            not _is_number(interval)
            or not math.isfinite(interval)
            or interval != int(interval)
        ):
            raise ValueError("interval_s must be a whole number of seconds")
        if not MIN_INTERVAL_S <= interval <= MAX_INTERVAL_S:
            raise ValueError(
                f"interval_s must be from {MIN_INTERVAL_S} to {MAX_INTERVAL_S} seconds"
            )
        config["interval_s"] = int(interval)

    threshold = raw.get("cov_threshold")
    if threshold is not None:
        if not _is_number(threshold) or not math.isfinite(threshold) or threshold <= 0:
            raise ValueError("cov_threshold must be a number greater than 0")
        config["cov_threshold"] = float(threshold)

    if not config:
        raise ValueError("Set interval_s, cov_threshold, or both")
    return config


def format_duration(seconds: float) -> str:
    """90 -> "1 min 30 s", 3600 -> "1 h", 172800 -> "2 d"."""
    seconds = int(round(seconds))
    parts = []
    for unit, size in (("d", 86400), ("h", 3600), ("min", 60), ("s", 1)):
        count, seconds = divmod(seconds, size)
        if count:
            parts.append(f"{count} {unit}")
        if len(parts) == 2:
            break
    return " ".join(parts) or "0 s"


def describe_config(config: dict[str, Any]) -> str:
    """ "every 5 min, and whenever it changes by 0.5": for logs and screens."""
    parts = []
    if config.get("interval_s") is not None:
        parts.append(f"every {format_duration(config['interval_s'])}")
    if config.get("cov_threshold") is not None:
        parts.append(f"whenever it changes by {config['cov_threshold']:g}")
    return ", and ".join(parts) if parts else "never"


@dataclass(frozen=True, slots=True)
class TrendRule:
    interval_s: int | None
    cov_threshold: float | None

    @classmethod
    def from_config(cls, config: Any) -> TrendRule:
        clean = normalize_config(config)
        return cls(clean.get("interval_s"), clean.get("cov_threshold"))


# ---- values -----------------------------------------------------------------------------


def to_number(value: Any) -> float | None:
    """The number to record for a reading, or None if it cannot be trended."""
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


# ---- the sampler -----------------------------------------------------------------------


class Logged(NamedTuple):
    time: datetime
    value: float
    reason: str  # "start", "interval" or "cov"


class Sampler:
    """Decides, reading by reading, which ones to record for one point.

    Feed it every reading in time order with offer(); it answers with what to record,
    or None. It holds only a little state: the last value recorded and the last
    interval slot recorded."""

    def __init__(self, rule: TrendRule, discrete: bool = False) -> None:
        self.rule = rule
        self.discrete = discrete
        self._newest: datetime | None = (
            None  # the newest reading seen, so an old or repeated one is ignored
        )
        self._recorded: float | None = None  # the last value recorded
        self._slot: int | None = None  # the interval slot last recorded

    def _slot_of(self, when: datetime) -> int | None:
        interval = self.rule.interval_s
        return None if interval is None else int(when.timestamp() // interval)

    def seed(self, when: datetime, value: float) -> None:
        """Carry on from the last record already stored, after a restart: the first
        reading is then not recorded again, and the schedule and COV baseline continue.
        """
        self._newest = when
        self._recorded = value
        self._slot = self._slot_of(when)

    def offer(self, when: datetime, value: Any) -> Logged | None:
        number = to_number(value)
        if number is None:
            return None
        if self._newest is not None and when <= self._newest:
            return None  # an old reading, or the same one again
        self._newest = when

        reason = None
        slot = self._slot_of(when)
        if self._recorded is None:
            reason = "start"
        elif slot is not None and slot != self._slot:
            reason = "interval"
        elif self.rule.cov_threshold is not None and self._changed(
            number, isinstance(value, bool)
        ):
            reason = "cov"
        if reason is None:
            return None

        self._recorded = number
        # A new slot always records as "interval" (above), so a COV record can only fall in the slot
        # already recorded: setting it here leaves the schedule exactly as it was.
        self._slot = slot
        return Logged(when, number, reason)

    def _changed(self, number: float, is_flag: bool) -> bool:
        assert self._recorded is not None and self.rule.cov_threshold is not None
        if self.discrete or is_flag:
            return number != self._recorded
        return abs(number - self._recorded) >= self.rule.cov_threshold * (
            1 - _RELATIVE_TOLERANCE
        )


# ---- readings off the bus --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Reading:
    point_id: int
    value: Any
    ok: bool  # the read succeeded
    time: datetime  # timezone-aware


def is_good(quality: Any) -> bool:
    """The poller says "OK" (or 0, in older versions) when a read worked."""
    if isinstance(quality, str):
        return quality.strip().upper() in ("OK", "GOOD")
    if isinstance(quality, bool):
        return False
    return quality == 0


def parse_readings(batch: dict[str, Any]) -> tuple[list[Reading], list[str]]:
    """Turn a bus batch ({"12": {"value", "quality", "time"}}) into readings.
    Returns (readings, keys that were malformed). {"alarm": ...} notices carry no
    time: they are not readings, and are skipped silently."""
    readings: list[Reading] = []
    malformed: list[str] = []
    for key, entry in batch.items():
        if not isinstance(entry, dict) or "time" not in entry:
            continue
        try:
            quality = entry.get(
                "quality", entry.get("status")
            )  # the SSE snapshot calls it "status"
            when = datetime.fromisoformat(entry["time"])
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            readings.append(
                Reading(int(key), entry.get("value"), is_good(quality), when)
            )
        except (ValueError, TypeError, AttributeError):
            malformed.append(str(key))
    return readings, malformed
