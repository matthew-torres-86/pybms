"""
The small records passed between the trend modules. Standard library only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, NamedTuple


class Sample(NamedTuple):
    """One recorded value: what goes into the timeseries database."""

    point_id: int  # points.id
    time: datetime  # timezone-aware, the time of the reading
    value: float


class Bucket(NamedTuple):
    """A stretch of samples summarised: what a chart of a long period shows."""

    time: datetime  # the start of the stretch
    avg: float
    min: float
    max: float
    # count: int


@dataclass(frozen=True, slots=True)
class TrendSetup:
    """What the engine needs to know about one enabled trend extension."""

    point_id: int
    config: dict[str, Any]  # {"interval_s": ..., "cov_threshold": ...}
    discrete: (
        bool  # a binary or multistate point: any change counts, whatever the threshold
    )
