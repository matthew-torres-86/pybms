"""
SQLAlchemy ORM models for dart-bms.
"""

from datetime import datetime

from sqlalchemy import (
    ForeignKey,
)
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from app.db.models.base import Base


class User(Base):
    """User account model."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    email: Mapped[str] = mapped_column(unique=True, index=True, nullable=True)
    username: Mapped[str] = mapped_column(unique=True, index=True, nullable=True)
    display_name: Mapped[str] = mapped_column(nullable=False)
    password_hash: Mapped[str] = mapped_column(nullable=True)
    role: Mapped[str] = mapped_column(nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    is_saml_user: Mapped[bool] = mapped_column(nullable=False, default=True)
    theme: Mapped[str] = mapped_column(nullable=False, default="light")
    timezone: Mapped[str] = mapped_column(nullable=False, default="America/New_York")
    landing_graphic_id: Mapped[int] = mapped_column(
        ForeignKey("graphics.id"), nullable=True
    )
    last_login: Mapped[datetime] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        nullable=False, default=datetime.now, onupdate=datetime.now
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email}, username={self.username}, role={self.role})>"
