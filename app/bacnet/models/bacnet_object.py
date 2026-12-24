from enum import StrEnum

from pydantic import BaseModel

from app.api.models.point import PointType


class ObjectType(StrEnum):
    DEVICE = "device"
    NETWORK_PORT = "network-port"
    AI = "analog-input"
    AO = "analog-output"
    AV = "analog-value"
    BI = "binary-input"
    BO = "binary-output"
    BV = "binary-value"
    MSV = "multi-state-value"
    CV = "characterstring-value"

    def is_point(self) -> bool:
        return (
            self == ObjectType.AI
            or self == ObjectType.AO
            or self == ObjectType.BI
            or self == ObjectType.BO
            or self == ObjectType.MSV
            or self == ObjectType.CV
            or self == ObjectType.AV
            or self == ObjectType.BV
        )

    def properties(self) -> list[str]:
        COMMON_PROPERTIES = ["objectName", "description", "presentValue"]

        if self == ObjectType.AI or self == ObjectType.AO or self == ObjectType.AV:
            return COMMON_PROPERTIES + ["units"]
        if self == ObjectType.BI or self == ObjectType.BO or self == ObjectType.BV:
            return COMMON_PROPERTIES + ["inactiveText", "activeText"]
        if self == ObjectType.MSV:
            return COMMON_PROPERTIES + ["stateText"]
        if self == ObjectType.CV:
            return COMMON_PROPERTIES
        return ["objectName"]

    def to_point_type(self) -> PointType:
        if self == ObjectType.AI or self == ObjectType.AV or self == ObjectType.AO:
            return PointType.NUMERIC
        if (
            self == ObjectType.BI
            or self == ObjectType.BO
            or self == ObjectType.BV
            or self == ObjectType.BI
        ):
            return PointType.BOOLEAN
        if self == ObjectType.MSV:
            return PointType.ENUM
        if self == ObjectType.CV:
            return PointType.STRING
        raise ValueError(f"Unsupported object type: {self}")


class BACnetObject(BaseModel):
    instance: int
    object_type: ObjectType
    name: str | None = None
    description: str | None = None
