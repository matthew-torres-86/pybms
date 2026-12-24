from app.bacnet.models.bacnet_object import BACnetObject


class BACnetPoint(BACnetObject):
    present_value: bool | float | str | None = None
