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
