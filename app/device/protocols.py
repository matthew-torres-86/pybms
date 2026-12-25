from typing import TYPE_CHECKING

from app.api.models.device import Device
from app.device.registry import device_type_registry

device_type_registry.freeze()
if TYPE_CHECKING:
    AnyDevice = Device  # what Pylance sees
else:
    AnyDevice = device_type_registry.annotation()  # what FastAPI sees
