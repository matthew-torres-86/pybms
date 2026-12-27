"""
Audit trail: one row for every write attempt that reached the equipment layer,
successful or not. Rows outlive the point (point_id becomes NULL if the point
is deleted), so history survives.

Import this module from Alembic's env.py so the table is registered.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

# adjust if these live in another module in your project
from app.db.models.base import Base, UTCDateTime


class PointWriteAudit(Base):
    __tablename__ = "point_write_audit"

    id: Mapped[int] = mapped_column(primary_key=True)
    time: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    point_id: Mapped[int | None] = mapped_column(
        ForeignKey("points.id", ondelete="SET NULL"), index=True
    )
    actor: Mapped[str] = mapped_column(String(128))  # who
    action: Mapped[str] = mapped_column(String(8))  # "write" | "release"
    priority: Mapped[int] = mapped_column(SmallInteger)
    old_value: Mapped[str] = mapped_column(nullable=True)  # last polled value
    new_value: Mapped[str] = mapped_column(
        nullable=True
    )  # what was sent (null = release)
    read_back: Mapped[str] = mapped_column(
        nullable=True
    )  # what the point read afterwards
    success: Mapped[bool]
    error: Mapped[str | None] = mapped_column(Text)
