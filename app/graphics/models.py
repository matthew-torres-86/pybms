"""
Pydantic models for graphics and widgets with comprehensive validation.
"""

import json
from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field, field_validator


class WidgetBinding(BaseModel):
    """BACnet point binding for a widget."""
    point_id: str = Field(..., description="Composite point ID (address:type:instance)")
    readable: bool = Field(True, description="Can read this point")
    writable: bool = Field(False, description="Can write to this point")


class WidgetConfig(BaseModel):
    """Base widget configuration with type-specific settings."""
    type: str = Field(..., description="Widget type")
    title: str = Field(..., description="Display title")
    x: int = Field(..., description="X position (pixels)")
    y: int = Field(..., description="Y position (pixels)")
    width: int = Field(200, description="Width (pixels)")
    height: int = Field(150, description="Height (pixels)")
    point_binding: Optional[WidgetBinding] = None
    config: Dict[str, Any] = Field(default_factory=dict)


class Widget(BaseModel):
    """Individual widget specification."""
    id: str = Field(..., description="Unique widget ID")
    type: str = Field(..., description="Widget type (value_display, gauge, etc.)")
    title: str = Field(..., description="Display title")
    x: int = Field(..., ge=0, description="X position (pixels)")
    y: int = Field(..., ge=0, description="Y position (pixels)")
    width: int = Field(200, ge=50, description="Width (pixels)")
    height: int = Field(150, ge=50, description="Height (pixels)")
    point_binding: Optional[WidgetBinding] = None
    config: Dict[str, Any] = Field(default_factory=dict)

    @field_validator('id')
    @classmethod
    def validate_id(cls, v):
        if not v or len(v) == 0:
            raise ValueError('Widget ID cannot be empty')
        return v

    @field_validator('type')
    @classmethod
    def validate_type(cls, v):
        valid_types = [
            'value_display', 'gauge', 'status_light',
            'toggle', 'slider', 'setpoint', 'chart'
        ]
        if v not in valid_types:
            raise ValueError(f'Widget type must be one of {valid_types}')
        return v


class GraphicCreate(BaseModel):
    """Create a new graphic."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    svg_background: str = Field(default="<svg></svg>")
    widgets: List[Widget] = Field(default_factory=list)


class GraphicUpdate(BaseModel):
    """Update an existing graphic."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    svg_background: Optional[str] = None
    widgets: Optional[List[Widget]] = None


class GraphicResponse(BaseModel):
    """Response model for a graphic."""
    id: int
    name: str
    slug: str
    description: Optional[str]
    svg_background: str
    widgets: List[Widget]
    is_published: bool
    created_by: int
    updated_by: Optional[int]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class GraphicListResponse(BaseModel):
    """Response model for graphic list."""
    id: int
    name: str
    slug: str
    description: Optional[str]
    is_published: bool
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


class GraphicStore(BaseModel):
    """Internal model for storing widgets as JSON in database."""
    widgets_json: str = Field(description="Widgets stored as JSON string")

    @classmethod
    def from_widgets(cls, widgets: List[Widget]) -> "GraphicStore":
        """Create storage model from widget list."""
        return cls(widgets_json=json.dumps([w.model_dump() for w in widgets]))

    def to_widgets(self) -> List[Widget]:
        """Parse widgets from JSON string."""
        if not self.widgets_json or self.widgets_json == '[]':
            return []
        try:
            data = json.loads(self.widgets_json)
            if not isinstance(data, list):
                return []
            return [Widget(**item) for item in data]
        except (json.JSONDecodeError, ValueError):
            return []


__all__ = [
    "Widget",
    "WidgetBinding",
    "WidgetConfig",
    "GraphicCreate",
    "GraphicUpdate",
    "GraphicResponse",
    "GraphicListResponse",
    "GraphicStore",
]
