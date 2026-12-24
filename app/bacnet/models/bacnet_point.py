from enum import StrEnum

from app.api.models.point import Point, PointConfig, PointType
from app.bacnet.models.bacnet_object import BACnetObject, ObjectType
from app.db.models.point import Point as DBPoint


class PointStatus(StrEnum):
    OK = "OK"
    STALE = "STALE"
    FAULT = "FAULT"


class BACnetPointConfig(PointConfig):
    object_type: ObjectType
    instance: int


class BACnetPoint(Point):
    units: str | None = None
    state_text: dict[int, str] | None = None
    object_type: ObjectType
    instance: int

    @property
    def config(self) -> BACnetPointConfig:
        return BACnetPointConfig(
            object_type=self.object_type,
            instance=self.instance,
            units=self.units,
            state_text=self.state_text,
        )

    @classmethod
    def from_discovery(cls, object: BACnetObject):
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
        )
