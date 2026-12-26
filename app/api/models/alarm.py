"""
Request and response models for alarms.

Creating an alarm picks its type with `kind`:

  {"kind": "NUMERIC", "high_limit": 80, "delay_s": 30}
  {"kind": "NUMERIC", "low_limit": 60, "high_limit": 80, "delay_s": 30}
  {"kind": "BOOLEAN", "alarm_state": true, "delay_s": 10}
"""

from datetime import datetime
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


def check_limits(low: float | None, high: float | None) -> None:
    """Shared by create and update. Raises ValueError with a readable message."""
    if low is None and high is None:
        raise ValueError("Set at least one of low_limit and high_limit")
    if low is not None and high is not None and low > high:
        raise ValueError("low_limit must not be greater than high_limit")


class _AlarmFields(BaseModel):
    name: str | None = Field(None, max_length=128)
    enabled: bool = True
    # Seconds the condition must hold to trigger AND to return to normal
    delay_s: float = Field(0.0, ge=0, le=86400)


class NumericAlarmCreate(_AlarmFields):
    kind: Literal["NUMERIC"] = "NUMERIC"
    low_limit: float | None = None
    high_limit: float | None = None

    @model_validator(mode="after")
    def _limits(self) -> "NumericAlarmCreate":
        check_limits(self.low_limit, self.high_limit)
        return self


class BooleanAlarmCreate(_AlarmFields):
    kind: Literal["BOOLEAN"] = "BOOLEAN"
    alarm_state: bool  # alarm when the point equals this


AlarmCreate = Annotated[
    Union[NumericAlarmCreate, BooleanAlarmCreate],
    Field(discriminator="kind"),
]


class AlarmUpdate(BaseModel):
    """Partial update. Which fields apply depends on the alarm's kind (checked in crud)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, max_length=128)
    enabled: bool | None = None
    delay_s: float | None = Field(None, ge=0, le=86400)
    low_limit: float | None = None
    high_limit: float | None = None
    alarm_state: bool | None = None


class AlarmRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    point_id: int
    kind: Literal["NUMERIC", "BOOLEAN"]
    name: str | None
    enabled: bool
    delay_s: float
    # Only the fields for this kind are filled in
    low_limit: float | None = None
    high_limit: float | None = None
    alarm_state: bool | None = None
    state: Literal["NORMAL", "ALARM"]
    state_since: datetime | None
    created_at: datetime
    updated_at: datetime


class AlarmEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    extension_id: int | None
    point_id: int
    state: Literal["NORMAL", "ALARM"]
    value: Any
    message: str
    time: datetime
