from enum import StrEnum

from app.api.models.base import Base


class Protocol(StrEnum):
    BACNETIP = "BACNETIP"
    MODBUS = "MODBUS"
    MQTT = "MQTT"


class DeviceConfig(Base):
    pass
