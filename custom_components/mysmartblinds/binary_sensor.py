"""How a blind is being charged."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlindsEntry
from .blind import Blind
from .entity import BlindEntity
from .protocol import Status

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ChargingDescription(BinarySensorEntityDescription):
    """A kind of charging."""

    value: Callable[[Status], bool]


CHARGING = (
    ChargingDescription(key="solar_charging", value=lambda status: status.solar_charging),
    ChargingDescription(key="usb_charging", value=lambda status: status.usb_charging),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BlindsEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Two for each blind."""
    async_add_entities(
        Charging(blind, description)
        for blind in entry.runtime_data.blinds
        for description in CHARGING
    )


class Charging(BlindEntity, BinarySensorEntity):
    """Whether the battery is being charged this way."""

    entity_description: ChargingDescription
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, blind: Blind, description: ChargingDescription) -> None:
        super().__init__(blind, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Only with a recent reading."""
        return self.blind.readings_valid and self.blind.status is not None

    @property
    def is_on(self) -> bool | None:
        """As the motor last said."""
        return self.entity_description.value(self.blind.status) if self.blind.status else None
