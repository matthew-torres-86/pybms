"""
Alarm tables.

alarm_extensions   One row per alarm attached to a point. Numeric and boolean
                   extensions share the table (single-table inheritance);
                   `kind` says which. Current state lives here so it survives
                   restarts.
alarm_events       History. One row each time an alarm triggers or returns to
                   normal. Kept when an extension is deleted.

Import this module from Alembic's env.py (and wherever your models are
imported at startup) so the tables are registered on Base.metadata.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

# adjust if UTCDateTime lives in another module in your project
from app.db.models.base import Base, TimestampMixin, UTCDateTime


class AlarmExtension(TimestampMixin, Base):
    __tablename__ = "alarm_extensions"
    __table_args__ = (
        CheckConstraint("kind IN ('NUMERIC', 'BOOLEAN')", name="kind_valid"),
        CheckConstraint("state IN ('NORMAL', 'ALARM')", name="state_valid"),
        CheckConstraint("delay_s >= 0", name="delay_non_negative"),
        CheckConstraint(
            "kind <> 'NUMERIC' OR low_limit IS NOT NULL OR high_limit IS NOT NULL",
            name="numeric_needs_a_limit",
        ),
        CheckConstraint(
            "low_limit IS NULL OR high_limit IS NULL OR low_limit <= high_limit",
            name="limits_ordered",
        ),
        CheckConstraint(
            "kind <> 'BOOLEAN' OR alarm_state IS NOT NULL",
            name="boolean_needs_alarm_state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    point_id: Mapped[int] = mapped_column(
        ForeignKey("points.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(
        String(16)
    )  # discriminator, values: 'NUMERIC' | 'BOOLEAN'
    name: Mapped[str | None] = mapped_column(String(128))
    enabled: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    # Seconds the condition must hold, both to trigger and to return to normal
    delay_s: Mapped[float] = mapped_column(sa.Float, default=0.0, server_default="0")

    # Runtime state, written by the alarm engine
    state: Mapped[str] = mapped_column(
        String(8), default="NORMAL", server_default="NORMAL"
    )
    state_since: Mapped[datetime | None] = mapped_column(UTCDateTime())

    # Replaces Base's mapper args, so eager_defaults is repeated here
    __mapper_args__ = {"polymorphic_on": "kind", "eager_defaults": True}


class NumericAlarmExtension(AlarmExtension):
    """Alarms when the value is below low_limit or above high_limit (either may be unset)."""

    low_limit: Mapped[float | None] = mapped_column(sa.Float)
    high_limit: Mapped[float | None] = mapped_column(sa.Float)

    # "inline" loads the subclass columns in the same SELECT as the base class.
    # Without it, reading low_limit later triggers a lazy load, which fails in async code.
    __mapper_args__ = {"polymorphic_identity": "NUMERIC", "polymorphic_load": "inline"}


class BooleanAlarmExtension(AlarmExtension):
    """Alarms when the point equals alarm_state."""

    alarm_state: Mapped[bool | None] = mapped_column(sa.Boolean)

    __mapper_args__ = {"polymorphic_identity": "BOOLEAN", "polymorphic_load": "inline"}
