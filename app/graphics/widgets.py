"""Graphics widget definitions and models."""

from enum import Enum
from typing import Optional, Any, Dict
from pydantic import BaseModel, Field


class WidgetType(str, Enum):
    """Available widget types."""
    VALUE_DISPLAY = "value_display"
    GAUGE = "gauge"
    CHART = "chart"
    STATUS_LIGHT = "status_light"
    TOGGLE = "toggle"
    SLIDER = "slider"
    SETPOINT = "setpoint"


class PointBinding(BaseModel):
    """BACnet point binding for a widget."""
    point_id: str = Field(..., description="Composite point ID (address:type:instance)")
    readable: bool = Field(True, description="Can read this point")
    writable: bool = Field(False, description="Can write to this point")


class WidgetConfig(BaseModel):
    """Widget configuration."""
    id: str = Field(..., description="Unique widget ID")
    type: WidgetType = Field(..., description="Widget type")
    title: str = Field(..., description="Display title")
    x: int = Field(..., description="X position (pixels)")
    y: int = Field(..., description="Y position (pixels)")
    width: int = Field(200, description="Width (pixels)")
    height: int = Field(150, description="Height (pixels)")
    point_binding: Optional[PointBinding] = Field(None, description="BACnet point binding")
    
    # Type-specific config
    config: Dict[str, Any] = Field(default_factory=dict, description="Type-specific config")


class ValueDisplayConfig(BaseModel):
    """Value display widget config."""
    decimal_places: int = Field(1, description="Decimal places to show")
    unit: str = Field("", description="Unit suffix (°F, %, etc.)")
    min_value: Optional[float] = None
    max_value: Optional[float] = None


class GaugeConfig(BaseModel):
    """Gauge widget config."""
    min_value: float = Field(0, description="Gauge minimum")
    max_value: float = Field(100, description="Gauge maximum")
    unit: str = Field("", description="Unit label")
    warning_threshold: Optional[float] = None
    alarm_threshold: Optional[float] = None
    color_low: str = Field("#2196F3", description="Low value color")
    color_mid: str = Field("#4CAF50", description="Mid value color")
    color_high: str = Field("#FF9800", description="High value color")


class ChartConfig(BaseModel):
    """Time-series chart widget config."""
    duration_minutes: int = Field(60, description="Time window to display")
    update_interval_seconds: int = Field(5, description="Update frequency")
    max_points: int = Field(120, description="Max data points to keep")
    unit: str = Field("", description="Y-axis unit")
    line_color: str = Field("#667eea", description="Line color")
    fill_color: str = Field("rgba(102, 126, 234, 0.1)", description="Fill color")


class StatusLightConfig(BaseModel):
    """Status light widget config."""
    on_color: str = Field("#4CAF50", description="On/True color")
    off_color: str = Field("#f44336", description="Off/False color")
    on_text: str = Field("ON", description="Text when on")
    off_text: str = Field("OFF", description="Text when off")
    blink_on_alarm: bool = Field(False, description="Blink if in alarm")


class ToggleConfig(BaseModel):
    """Toggle/switch widget config."""
    on_text: str = Field("ON", description="On state text")
    off_text: str = Field("OFF", description="Off state text")
    on_color: str = Field("#4CAF50", description="On color")
    off_color: str = Field("#ccc", description="Off color")
    require_confirm: bool = Field(False, description="Confirm before toggle")


class SliderConfig(BaseModel):
    """Slider widget config."""
    min_value: float = Field(0, description="Minimum value")
    max_value: float = Field(100, description="Maximum value")
    step: float = Field(1, description="Step size")
    unit: str = Field("", description="Unit label")
    show_value: bool = Field(True, description="Show current value")


class SetpointConfig(BaseModel):
    """Setpoint widget config."""
    min_value: float = Field(60, description="Minimum settable value")
    max_value: float = Field(90, description="Maximum settable value")
    step: float = Field(1, description="Step size")
    unit: str = Field("", description="Unit label")
    require_confirm: bool = Field(True, description="Confirm before set")
    priority: int = Field(10, description="BACnet write priority (1-16)")


__all__ = [
    "WidgetType",
    "PointBinding",
    "WidgetConfig",
    "ValueDisplayConfig",
    "GaugeConfig",
    "ChartConfig",
    "StatusLightConfig",
    "ToggleConfig",
    "SliderConfig",
    "SetpointConfig",
]
