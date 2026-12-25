from typing import TYPE_CHECKING

from app.api.models.point import Point
from app.point.registry import point_registry

point_registry.freeze()
if TYPE_CHECKING:
    AnyPoint = Point  # what Pylance sees
else:
    AnyPoint = point_registry.annotation()  # what FastAPI sees
