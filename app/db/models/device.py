"""
SQLAlchemy ORM models for dart-bms.
"""

from datetime import datetime

from sqlalchemy import (
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)


class Base(DeclarativeBase):
    pass


class Device(Base):
    """BACnet device discovery cache."""

    __tablename__ = "bacnet_devices"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    address: Mapped[str] = mapped_column(unique=True, nullable=False, index=True)
    instance: Mapped[int] = mapped_column(unique=True, nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(nullable=True)
    vendor_name: Mapped[str | None] = mapped_column(nullable=True)
    vendor_id: Mapped[int | None] = mapped_column(nullable=True)
    model: Mapped[str | None] = mapped_column(nullable=True)
    last_seen: Mapped[datetime | None] = mapped_column(nullable=True)
    is_online: Mapped[bool] = mapped_column(nullable=False, default=False)

    # Relationships
    points = relationship(
        "BACnetPoint", back_populates="device", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return (
            f"<Device(id={self.id}, address={self.address}, instance={self.instance})>"
        )


class Point(Base):
    """BACnet point registry cache."""

    __tablename__ = "bacnet_points"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey("bacnet_devices.id"), nullable=False
    )
    address: Mapped[str] = mapped_column(nullable=False)
    obj_type: Mapped[str] = mapped_column(nullable=False)
    instance: Mapped[int] = mapped_column(nullable=False)
    name: Mapped[str | None] = mapped_column(nullable=True)
    description: Mapped[str | None] = mapped_column(nullable=True)
    units: Mapped[str | None] = mapped_column(nullable=True)
    point_id: Mapped[str] = mapped_column(
        unique=True, nullable=False, index=True
    )  # Composite key

    # Relationships
    device = relationship("Device", back_populates="points")

    __table_args__ = (
        UniqueConstraint(
            "address",
            "obj_type",
            "instance",
            name="uq_bacnet_point_address_type_instance",
        ),
    )

    def __repr__(self) -> str:
        return f"<Point(id={self.id}, point_id={self.point_id})>"
