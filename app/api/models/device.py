from abc import ABC, abstractmethod
from typing import Optional

from app.api.models.base import Base
from app.api.models.protocol import DeviceConfig, Protocol
from app.db.models.device import Device as DBDevice


class Device(Base, ABC):
    name: str
    description: Optional[str]
    protocol: Protocol
    enabled: bool

    @property
    @abstractmethod
    def config(self) -> DeviceConfig: ...

    @classmethod
    def from_db(cls, db_obj: DBDevice):
        return cls(
            name=db_obj.name,
            description=db_obj.description,
            protocol=Protocol(db_obj.protocol),
            enabled=db_obj.enabled,
        )

    def to_db(self) -> DBDevice:
        return DBDevice(
            name=self.name,
            description=self.description,
            protocol=self.protocol.value,
            enabled=self.enabled,
            config=self.config.model_dump(),
        )


DEVICE_TYPES: dict[Protocol, type[Device]] = {}


def device_from_db(db_obj: DBDevice) -> Device:
    return DEVICE_TYPES[Protocol(db_obj.protocol)].from_db(db_obj)
