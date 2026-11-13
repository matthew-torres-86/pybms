"""
SQLAlchemy ORM models for dart-bms.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class User(Base):
    """User account model."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=True)
    username = Column(String(255), unique=True, index=True, nullable=True)
    display_name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=True)
    role = Column(String(20), nullable=False, default="viewer")
    is_active = Column(Boolean, nullable=False, default=True)
    is_saml_user = Column(Boolean, nullable=False, default=True)
    theme = Column(String(10), nullable=False, default="light")
    timezone = Column(String(50), nullable=False, default="America/New_York")
    landing_graphic_id = Column(Integer, ForeignKey("graphics.id"), nullable=True)
    last_login = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    created_graphics = relationship("Graphic", foreign_keys="Graphic.created_by", back_populates="creator")
    updated_graphics = relationship("Graphic", foreign_keys="Graphic.updated_by", back_populates="updater")

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email}, username={self.username}, role={self.role})>"


class Graphic(Base):
    """Graphic/dashboard model."""

    __tablename__ = "graphics"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    slug = Column(String(255), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)
    svg_background = Column(Text, nullable=False)
    widgets = Column(Text, nullable=False)  # JSON array
    is_published = Column(Boolean, nullable=False, default=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    creator = relationship("User", foreign_keys=[created_by], back_populates="created_graphics")
    updater = relationship("User", foreign_keys=[updated_by])

    def __repr__(self) -> str:
        return f"<Graphic(id={self.id}, name={self.name}, slug={self.slug})>"


class PointHistory(Base):
    """BACnet point history records."""

    __tablename__ = "point_history"

    id = Column(Integer, primary_key=True, index=True)
    point_id = Column(String(128), nullable=False, index=True)  # "{address}:{obj_type}:{instance}"
    value_numeric = Column(Float, nullable=True)
    value_text = Column(String(64), nullable=True)
    timestamp = Column(DateTime, nullable=False, index=True, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_point_history_point_id_timestamp", "point_id", "timestamp"),
    )

    def __repr__(self) -> str:
        return f"<PointHistory(point_id={self.point_id}, timestamp={self.timestamp})>"


class BACnetDevice(Base):
    """BACnet device discovery cache."""

    __tablename__ = "bacnet_devices"

    id = Column(Integer, primary_key=True, index=True)
    address = Column(String(64), unique=True, nullable=False, index=True)
    device_id = Column(Integer, unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=True)
    vendor = Column(String(255), nullable=True)
    model = Column(String(255), nullable=True)
    last_seen = Column(DateTime, nullable=True)
    is_online = Column(Boolean, nullable=False, default=False)

    # Relationships
    points = relationship("BACnetPoint", back_populates="device", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<BACnetDevice(id={self.id}, address={self.address}, device_id={self.device_id})>"


class BACnetPoint(Base):
    """BACnet point registry cache."""

    __tablename__ = "bacnet_points"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(Integer, ForeignKey("bacnet_devices.id"), nullable=False)
    address = Column(String(64), nullable=False)
    obj_type = Column(String(32), nullable=False)
    instance = Column(Integer, nullable=False)
    name = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    units = Column(String(32), nullable=True)
    point_id = Column(String(128), unique=True, nullable=False, index=True)  # Composite key

    # Relationships
    device = relationship("BACnetDevice", back_populates="points")

    __table_args__ = (
        UniqueConstraint("address", "obj_type", "instance", name="uq_bacnet_point_address_type_instance"),
    )

    def __repr__(self) -> str:
        return f"<BACnetPoint(id={self.id}, point_id={self.point_id})>"
