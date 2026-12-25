from enum import StrEnum
from typing import Literal

from app.api.models.point import Point, PointConfig, PointType
from app.api.models.protocol import Protocol
from app.bacnet.models.bacnet_object import BACnetObject, ObjectType
from app.db.models.point import Point as DBPoint
from app.point.registry import point_registry


class PointStatus(StrEnum):
    OK = "OK"
    STALE = "STALE"
    FAULT = "FAULT"


class BACnetPointConfig(PointConfig):
    object_type: ObjectType
    instance: int


@point_registry.register
class BACnetPoint(Point):
    units: str | None = None
    state_text: dict[int, str] | None = None
    object_type: ObjectType
    instance: int
    protocol: Literal[Protocol.BACNETIP] = Protocol.BACNETIP  # type: ignore

    @property
    def config(self) -> BACnetPointConfig:
        return BACnetPointConfig(
            object_type=self.object_type,
            instance=self.instance,
            units=self.units,
            state_text=self.state_text,
        )

    @classmethod
    def from_discovery(cls, object: BACnetObject, device_id: int):
        if not object.object_type.is_point():
            raise ValueError("Object is not a point")

        return cls(
            type=object.object_type.to_point_type(),
            enabled=True,
            writable=True,
            object_type=object.object_type,
            instance=object.instance,
            name=object.name or f"{object.object_type.value}_{object.instance}",
            description=object.description,
            protocol=Protocol.BACNETIP,
            device_id=device_id,
        )

    @classmethod
    def from_db(cls, db_obj: DBPoint):
        return cls(
            type=PointType(db_obj.type),
            enabled=db_obj.enabled,
            writable=db_obj.writable,
            object_type=db_obj.config["object_type"],
            instance=db_obj.config["instance"],
            name=db_obj.name,
            description=db_obj.description,
            device_id=db_obj.device_id,
        )
