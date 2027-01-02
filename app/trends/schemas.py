"""
What the trend API accepts and returns.

The limits on the settings come from sampling.py, so they are stated in one place.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.trends.sampling import (
    MAX_INTERVAL_S,
    MIN_INTERVAL_S,
    describe_config,
    normalize_config,
)


class TrendConfig(BaseModel):
    """When to record a sample. Set interval_s, cov_threshold, or both (either one triggers a record)."""

    model_config = ConfigDict(extra="forbid")

    interval_s: int | None = Field(
        None,
        strict=True,
        ge=MIN_INTERVAL_S,
        le=MAX_INTERVAL_S,
        description="Record on a schedule, every this many seconds (300 = every 5 minutes, 900 = 15). "
        "Schedules follow the clock: every 5 minutes means at :00, :05, :10 ...",
    )
    cov_threshold: float | None = Field(
        None,
        strict=True,
        gt=0,
        allow_inf_nan=False,
        description="Record whenever the value has moved this far from the last recorded value. "
        "On/off and multistate points record every change, whatever this is.",
    )

    @model_validator(mode="after")
    def _needs_a_trigger(self) -> TrendConfig:
        if self.interval_s is None and self.cov_threshold is None:
            raise ValueError("Set interval_s, cov_threshold, or both")
        return self

    def to_stored(self) -> dict[str, Any]:
        """What is kept in trend_extensions.config: only the settings that are set."""
        return normalize_config(self.model_dump(exclude_none=True))


class TrendCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    config: TrendConfig


class TrendUpdate(BaseModel):
    """Change whether it is enabled, its config, or both. A config REPLACES the old one: to stop
    the schedule but keep change-of-value, send {"config": {"cov_threshold": 0.5}}."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    config: TrendConfig | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> TrendUpdate:
        if not self.model_fields_set:
            raise ValueError("Nothing to change")
        for name in self.model_fields_set:  # a field that is sent cannot be null
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class TrendRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    point_id: int
    enabled: bool
    config: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def schedule(self) -> str:
        """The settings in words, for a screen: "every 5 min, and whenever it changes by 0.5"."""
        try:
            return describe_config(self.config)
        except Exception:  # a hand-edited row: still show it
            return ""


class TrendDetail(TrendRead):
    first_sample: datetime | None = (
        None  # None: nothing recorded yet (or the database could not be asked)
    )
    last_sample: datetime | None = None


class SamplePoint(BaseModel):
    time: datetime
    value: float


class BucketPoint(BaseModel):
    time: datetime  # the start of the bucket
    avg: float
    min: float
    max: float
    count: int


class TrendData(BaseModel):
    point_id: int
    start: datetime
    end: datetime
    bucket_s: int | None  # None: raw samples
    truncated: bool  # more raw samples than `limit` were in the range: the newest are not shown
    samples: list[SamplePoint] | None = None  # when bucket_s is None
    buckets: list[BucketPoint] | None = None  # when bucket_s is given
