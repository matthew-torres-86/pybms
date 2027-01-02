from abc import ABC, abstractmethod
from typing import Optional

from pydantic import ConfigDict, Field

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


class DeviceEdit(Base):
    """What to change. Only the fields that are SENT are touched. The values are checked properly by
    logic.clean_edit, which also says why in plain words; the limits here just stop absurd input early.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, max_length=400)
    description: str | None = Field(None, max_length=2000)
    enabled: bool | None = None
    address: str | None = Field(None, max_length=64)
    port: int | None = None
    network_number: int | None = None  # null: no router in between


DEVICE_TYPES: dict[Protocol, type[Device]] = {}


def device_from_db(db_obj: DBDevice) -> Device:
    return DEVICE_TYPES[Protocol(db_obj.protocol)].from_db(db_obj)
