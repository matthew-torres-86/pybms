import asyncio
import random

import BAC0
from BAC0.core.devices.local.factory import (
    analog_input,
    analog_value,
    binary_value,
)


async def main():
    async with BAC0.lite(deviceId=1235, port=47808, localObjName="HWS") as dev:
        # Declare objects (units via property strings)
        analog_input(
            instance=1,
            name="HWS-T",
            description="Hot Water Supply Temperature",
            properties={"units": "degreesFahrenheit"},
        ).add_objects_to_application(dev)
        analog_input(
            instance=2,
            name="HWR-T",
            description="Hot Water Return Temperature",
            properties={"units": "degreesFahrenheit"},
        ).add_objects_to_application(dev)
        binary_value(
            instance=1,
            name="SYS-ENA",
            description="System Enable Status",
            properties={"inactiveText": "off", "activeText": "on"},
        ).add_objects_to_application(dev)
        analog_input(
            instance=3,
            name="HWP-O",
            description="Hot Water Pump Output",
            properties={"units": "percent"},
        ).add_objects_to_application(dev)
        analog_value(
            instance=1,
            name="HWS-SP",
            description="Hot Water Supply Temperature Setpoint",
            properties={"units": "degreesFahrenheit"},
            writable=True,
        ).add_objects_to_application(dev)

        # Update values at runtime
        while True:
            if dev["HWS-T"] is not None:
                dev["HWS-T"].presentValue = random.uniform(59, 77)  # type: ignore
            if dev["HWR-T"] is not None:
                dev["HWR-T"].presentValue = random.uniform(59, 77)  # type: ignore
            if dev["SYS-ENA"] is not None:
                dev["SYS-ENA"].presentValue = random.choice([True, False])  # type: ignore
            if dev["HWP-O"] is not None:
                dev["HWP-O"].presentValue = random.uniform(0, 100)  # type: ignore
            await asyncio.sleep(60)


asyncio.run(main())
