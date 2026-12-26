from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base, UTCDateTime


class AlarmEvent(Base):
    __tablename__ = "alarm_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    # SET NULL: history outlives a deleted extension
    extension_id: Mapped[int | None] = mapped_column(
        ForeignKey("alarm_extensions.id", ondelete="SET NULL"), index=True
    )
    point_id: Mapped[int] = mapped_column(
        ForeignKey("points.id", ondelete="CASCADE"), index=True
    )
    state: Mapped[str] = mapped_column(
        String(8)
    )  # the state entered: "alarm" | "normal"
    value: Mapped[str] = mapped_column(String(256), nullable=True)
    message: Mapped[str] = mapped_column(String(256))
    time: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
