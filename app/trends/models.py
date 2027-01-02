"""
The trend extension table.

trend_extensions   One row per point that is trended (at most one: the history belongs to the
                   point, and one extension already covers "every 5 minutes AND on change").
                   Deleting a point deletes its extension. The samples themselves are NOT here:
                   they are in the timeseries database (store.py).

`config` holds the settings, validated by app/trends/sampling.py:

    {"interval_s": 300}                           every 5 minutes
    {"cov_threshold": 0.5}                        whenever the value moves 0.5 from the last record
    {"interval_s": 900, "cov_threshold": 0.5}     both: either one records a sample

Import this module from Alembic's env.py (and wherever your models are imported at
startup) so the table is registered on Base.metadata.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy import ForeignKey
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column

# the same imports as app/alarm/models.py: adjust if your modules are named differently
from app.db.models.base import Base, JSONType, TimestampMixin


class TrendExtension(TimestampMixin, Base):
    __tablename__ = "trend_extensions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # unique=True: one trend per point (and the index that finds it quickly)
    point_id: Mapped[int] = mapped_column(
        ForeignKey("points.id", ondelete="CASCADE"), unique=True
    )
    enabled: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    config: Mapped[dict[str, Any]] = mapped_column(MutableDict.as_mutable(JSONType))
