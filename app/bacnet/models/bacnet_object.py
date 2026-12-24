from enum import StrEnum

from pydantic import BaseModel


class ObjectType(StrEnum):
    DEVICE = "device"
    NETWORK_PORT = "network-port"
    AI = "analog-input"
    AO = "analog-output"
    BI = "binary-input"
    BO = "binary-output"
    MSV = "multi-state-value"
    CV = "characterstring-value"


class BACnetObject(BaseModel):
    instance: int
    object_type: ObjectType
