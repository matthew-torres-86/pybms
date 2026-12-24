import asyncio
import random

import BAC0
from BAC0.core.devices.local.factory import (
    analog_input,
    binary_output,
    character_string,
    make_state_text,
    multistate_value,
)


async def main():
    async with BAC0.lite(deviceId=1234, port=47808, localObjName="MyDevice") as dev:
        # Declare objects (units via property strings)
        analog_input(
            instance=1,
            name="TW1",
            description="Water temperature 1",
            properties={"units": "degreesCelsius"},
        ).add_objects_to_application(dev)
        binary_output(
            instance=2,
            name="Night",
            description="Day/Night flag",
            properties={"inactiveText": "day", "activeText": "night"},
        ).add_objects_to_application(dev)

        # State text for multistate
        lang_states = make_state_text(["en", "fr"])
        multistate_value(
            name="Language",
            description="Language for requests",
            presentValue=1,
            properties={"stateText": lang_states},
        ).add_objects_to_application(dev)

        # Commandable string
        character_string(
            name="Application_Status",
            description="Health/status",
            presentValue="Normal",
        ).add_objects_to_application(dev)

        # Update values at runtime
        while True:
            if dev["TW1"] is not None:
                dev["TW1"].presentValue = random.uniform(15, 25)
            if dev["Night"] is not None:
                dev["Night"].presentValue = random.choice([True, False])
            await asyncio.sleep(60)


asyncio.run(main())
