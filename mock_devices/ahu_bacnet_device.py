import asyncio
import random

import BAC0
from BAC0.core.devices.local.factory import (
    analog_input,
    analog_value,
    binary_value,
)


async def main():
    async with BAC0.lite(deviceId=1234, port=47808, localObjName="MyDevice") as dev:
        # Declare objects (units via property strings)
        analog_input(
            instance=1,
            name="OA-T",
            description="Outside Air Temperature",
            properties={"units": "degreesFahrenheit"},
        ).add_objects_to_application(dev)
        analog_input(
            instance=2,
            name="HTG-O",
            description="Heating Valve Output",
            properties={"units": "percent"},
        ).add_objects_to_application(dev)
        binary_value(
            instance=1,
            name="SF-S",
            description="Supply Fan Status",
            properties={"inactiveText": "off", "activeText": "on"},
        ).add_objects_to_application(dev)
        analog_input(
            instance=3,
            name="SA-T",
            description="Supply Air Temperature",
            properties={"units": "degreesFahrenheit"},
        ).add_objects_to_application(dev)
        analog_value(
            instance=1,
            name="SAT-SP",
            description="Supply Air Temperature Setpoint",
            properties={"units": "degreesFahrenheit"},
            writable=True,
        ).add_objects_to_application(dev)

        # Update values at runtime
        while True:
            if dev["OA-T"] is not None:
                dev["OA-T"].presentValue = random.uniform(59, 77)  # type: ignore
            if dev["HTG-O"] is not None:
                dev["HTG-O"].presentValue = random.uniform(0, 100)  # type: ignore
            if dev["SF-S"] is not None:
                dev["SF-S"].presentValue = random.choice([True, False])  # type: ignore
            if dev["SA-T"] is not None:
                dev["SA-T"].presentValue = random.uniform(59, 77)  # type: ignore
            await asyncio.sleep(60)


asyncio.run(main())
