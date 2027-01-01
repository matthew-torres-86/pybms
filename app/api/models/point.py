from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Optional

from app.api.models.base import Base
from app.api.models.protocol import Protocol
from app.db.models.point import Point as DBPoint


class PointType(StrEnum):
    NUMERIC = "NUMERIC"
    BOOLEAN = "BOOLEAN"
    ENUM = "ENUM"
    STRING = "STRING"


class PointConfig(Base):
    units: Optional[str]
    state_text: Optional[dict[int, str]]


class PointUpdate(Base, ABC):
    name: Optional[str] = None
    description: Optional[str] = None
    type: Optional[PointType] = None
    enabled: Optional[bool] = None
    writable: Optional[bool] = None
    state_text: Optional[dict[int, str]] = None
    units: Optional[str] = None


class Point(Base, ABC):
    name: str
    device_id: int
    description: Optional[str]
    type: PointType
    enabled: bool
    writable: bool
    present_value: Optional[float | bool | str] = None
    protocol: Protocol

    @property
    @abstractmethod
    def config(self) -> PointConfig: ...

    @classmethod
    def from_db(cls, db_obj: DBPoint):
        return cls(
            name=db_obj.name,
            device_id=db_obj.device_id,
            description=db_obj.description,
            type=PointType(db_obj.type),
            enabled=db_obj.enabled,
            writable=db_obj.writable,
            present_value=db_obj.present_value,
            protocol=Protocol(db_obj.protocol),
        )

    def to_db(self) -> DBPoint:
        return DBPoint(
            name=self.name,
            device_id=self.device_id,
            description=self.description,
            type=self.type.value,
            enabled=self.enabled,
            writable=self.writable,
            present_value=self.present_value,
            protocol=self.protocol.value,
            config=self.config.model_dump(),
        )


from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator


class WriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # true/false, a number, or text such as "on". Checked against the point's
    # kind by the server (app/writes/values.py), not here.
    value: bool | int | float | str | None = None
    release: bool = False  # relinquish this priority instead of writing a value
    priority: int | None = None  # default 8; only 8 to 16 are accepted

    @model_validator(mode="after")
    def _value_or_release(self) -> "WriteRequest":
        if self.release and self.value is not None:
            raise ValueError("Send either a value or release, not both")
        if not self.release and self.value is None:
            raise ValueError("A value is required, or set release to true")
        return self


class WriteResult(BaseModel):
    ok: bool = True
    # True when the point was read back afterwards and holds what was written
    # (for a release: when the release went through)
    confirmed: bool
    released: bool
    priority: int
    value: Any  # what the point reads after the write
    message: str  # ready to show to the user


class StateOption(BaseModel):
    value: bool | int  # false/true for a binary point, the state number for an enum
    text: str


class PointMenu(BaseModel):
    point_id: int
    label: str | None
    value: Any
    text: str | None = None  # the value's state text, if the point has one
    states: list[StateOption] | None = (
        None  # named choices for the Write window, if it has state text
    )
    units: str | None
    kind: (
        str | None
    )  # "analog" | "binary" | "multistate", or None if it cannot be written
    actions: list[
        str
    ]  # what this user can do with this point: ["write"] today, "trend" later
    minimum: float | None
    maximum: float | None
    priority: int  # the default
    priorities: list[int]  # the ones that may be chosen
