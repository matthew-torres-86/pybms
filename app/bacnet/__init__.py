"""BACnet/IP integration layer."""

from typing import TYPE_CHECKING

from app.api.models.device import Device
from app.api.models.registry import device_type_registry
from app.bacnet.cov import COVManager
from app.bacnet.driver import BACnetDriver

device_type_registry.freeze()
if TYPE_CHECKING:
    AnyDevice = Device  # what Pylance sees
else:
    AnyDevice = device_type_registry.annotation()  # what FastAPI sees

__all__ = [
    "BACnetDriver",
    "COVManager",
]
