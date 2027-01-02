"""
The time range of a request for trend data, checked. Standard library only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

DEFAULT_SPAN = timedelta(hours=24)
MAX_BUCKETS = 5000  # a chart cannot use more than this
DEFAULT_LIMIT = 5000
MAX_LIMIT = 20000


@dataclass(frozen=True, slots=True)
class Window:
    start: datetime  # inclusive
    end: datetime  # exclusive
    bucket_s: int | None  # None: raw samples
    limit: int


def _aware(when: datetime) -> datetime:
    return (
        when.replace(tzinfo=timezone.utc)
        if when.tzinfo is None
        else when.astimezone(timezone.utc)
    )


def resolve_window(
    start: datetime | None,
    end: datetime | None,
    bucket_s: int | None,
    limit: int,
    now: datetime,
) -> Window:
    """Fill in the defaults (the last 24 hours) and refuse what would be too much data.
    ValueError, in plain words, if the request cannot be served. A time without a
    zone is taken as UTC."""
    end = _aware(end) if end is not None else now
    start = _aware(start) if start is not None else end - DEFAULT_SPAN
    if start >= end:
        raise ValueError("start must be before end")
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be from 1 to {MAX_LIMIT}")
    if bucket_s is not None:
        if bucket_s < 1:
            raise ValueError("bucket_s must be at least 1 second")
        count = math.ceil((end - start).total_seconds() / bucket_s)
        if count > MAX_BUCKETS:
            needed = math.ceil((end - start).total_seconds() / MAX_BUCKETS)
            raise ValueError(
                f"That would be {count} buckets. Use bucket_s of at least {needed}, or a shorter range"
            )
    return Window(start, end, bucket_s, limit)
