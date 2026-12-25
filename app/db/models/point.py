"""
SQLAlchemy ORM models for dart-bms.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.db.models.device import Device

import sqlalchemy as sa
from sqlalchemy import (
    ForeignKey,
    String,
)
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
    relationship,
)

from app.db.models.base import Base, JSONType, TimestampMixin


class Point(TimestampMixin, Base):
    __tablename__ = "points"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(String(512))
    # analog | binary | multistate | string  (validated in the Pydantic layer)
    type: Mapped[str] = mapped_column(
        String(16), default="NUMERIC", server_default="NUMERIC"
    )
    protocol: Mapped[str] = mapped_column(
        String(16), default="BACNETIP", server_default="BACNETIP"
    )
    writable: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    enabled: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    status: Mapped[str | None] = mapped_column(
        String(12), default=None, server_default=None
    )
    present_value: Mapped[str | None] = mapped_column(default=None, server_default=None)
    value_updated_at: Mapped[datetime | None] = mapped_column(
        default=None, server_default=None
    )
    # Protocol-specific addressing: BACnet object/instance, MQTT topic, Modbus register
    config: Mapped[dict[str, Any]] = mapped_column(MutableDict.as_mutable(JSONType))

    device: Mapped["Device"] = relationship(back_populates="points")
