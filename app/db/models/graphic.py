"""
SQLAlchemy ORM models for dart-bms.
"""

from datetime import datetime

from sqlalchemy import (
    ForeignKey,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)


class Base(DeclarativeBase):
    pass


class Graphic(Base):
    """Graphic/dashboard model."""

    __tablename__ = "graphics"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(nullable=False)
    slug: Mapped[str] = mapped_column(unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(nullable=True)
    svg_background: Mapped[str] = mapped_column(nullable=False)
    widgets: Mapped[str] = mapped_column(nullable=False)  # JSON array
    is_published: Mapped[bool] = mapped_column(nullable=False, default=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        nullable=False, default=datetime.now, onupdate=datetime.now
    )

    # Relationships
    creator = relationship(
        "User", foreign_keys=[created_by], back_populates="created_graphics"
    )
    updater = relationship("User", foreign_keys=[updated_by])

    def __repr__(self) -> str:
        return f"<Graphic(id={self.id}, name={self.name}, slug={self.slug})>"
