"""
Protocol-agnostic inventory.

A Device is anything we talk to over some protocol (BACnet controller, MQTT
sensor gateway, Modbus meter). Protocol-specific details live in `config`
(JSON on SQLite, JSONB on PostgreSQL) and are validated by the Pydantic
discriminated unions in app/schemas/device.py. Adding a protocol therefore
needs no migration.

Naming note:
  Point.id        integer primary key, used by foreign keys (small, fast)
  Point.point_id  the human point ID ("AHU1-SAT") that graphics and APIs use
  *.point_pk      foreign key columns that reference Point.id
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.db.models.point import Point

from typing import Any

import sqlalchemy as sa
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base, JSONType, TimestampMixin


class Device(TimestampMixin, Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(String(512))
    # Discriminator: "bacnet" | "mqtt" | "modbus" | ...  (kept as a plain string
    # so a new protocol is a code change, not a schema change)
    protocol: Mapped[str] = mapped_column(String(32), index=True)
    enabled: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    last_seen: Mapped[datetime | None] = mapped_column(TIMESTAMP)

    # MutableDict so `device.config["port"] = 1` is tracked. Never store secrets
    # here: store the NAME of an environment variable or secret instead.
    config: Mapped[dict[str, Any]] = mapped_column(MutableDict.as_mutable(JSONType))

    points: Mapped[list["Point"]] = relationship(
        back_populates="device",
        cascade="all, delete-orphan",
        passive_deletes=True,  # let the database cascade, don't load every row
        order_by="Point.id",
    )
