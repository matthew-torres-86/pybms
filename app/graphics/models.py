"""Graphics and widget data models for validation."""

from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class WidgetThresholds(BaseModel):
    """Alert thresholds for widgets."""
    warn: Optional[float] = None
    critical: Optional[float] = None


class WidgetConfig(BaseModel):
    """Configuration for a single widget."""
    point_id: str = Field(..., description="BACnet point ID: 'address:obj_type:instance'")
    min: Optional[float] = 0
    max: Optional[float] = 100
    units: Optional[str] = None
    thresholds: Optional[WidgetThresholds] = None
    decimals: Optional[int] = 2


class Widget(BaseModel):
    """A single dashboard widget."""
    id: str = Field(..., description="Unique widget ID, e.g., 'widget-1'")
    type: str = Field(..., description="Widget type: gauge, dial, digital, trend, alarm-bell")
    x: int = Field(0, description="X position in pixels")
    y: int = Field(0, description="Y position in pixels")
    width: int = Field(200, description="Width in pixels")
    height: int = Field(200, description="Height in pixels")
    config: WidgetConfig = Field(..., description="Widget configuration")


class GraphicCreate(BaseModel):
    """Create a new graphic."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    svg_background: str = Field(..., description="SVG background as string")
    widgets: list[Widget] = Field(default_factory=list)


class GraphicUpdate(BaseModel):
    """Update an existing graphic."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    svg_background: Optional[str] = None
    widgets: Optional[list[Dict[str, Any]]] = None


class GraphicResponse(BaseModel):
    """Response model for a graphic."""
    id: int
    name: str
    slug: str
    description: Optional[str]
    svg_background: str
    widgets: list[Widget]
    is_published: bool
    created_by: int
    updated_by: Optional[int]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class GraphicListResponse(BaseModel):
    """Response model for listing graphics."""
    id: int
    name: str
    slug: str
    description: Optional[str]
    is_published: bool
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


__all__ = [
    "Widget",
    "WidgetConfig",
    "WidgetThresholds",
    "GraphicCreate",
    "GraphicUpdate",
    "GraphicResponse",
    "GraphicListResponse",
]
