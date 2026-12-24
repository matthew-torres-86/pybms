from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Optional

from app.api.models.base import Base
from app.db.models.point import Point as DBPoint


class PointType(StrEnum):
    NUMERIC = "NUMERIC"
    BOOLEAN = "BOOLEAN"
    ENUM = "ENUM"
    STRING = "STRING"


class PointConfig(Base):
    units: Optional[str]
    state_text: Optional[dict[int, str]]


class Point(Base, ABC):
    name: str
    description: Optional[str]
    type: PointType
    enabled: bool
    writable: bool
    present_value: Optional[float | bool | str] = None

    @property
    @abstractmethod
    def config(self) -> PointConfig: ...

    @classmethod
    def from_db(cls, db_obj: DBPoint):
        return cls(
            name=db_obj.name,
            description=db_obj.description,
            type=PointType(db_obj.type),
            enabled=db_obj.enabled,
            writable=db_obj.writable,
            present_value=db_obj.present_value,
        )

    def to_db(self) -> DBPoint:
        return DBPoint(
            name=self.name,
            description=self.description,
            type=self.type.value,
            enabled=self.enabled,
            writable=self.writable,
            present_value=self.present_value,
            config=self.config.model_dump(),
        )
