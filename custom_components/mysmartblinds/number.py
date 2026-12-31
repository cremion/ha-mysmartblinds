"""Where a blind goes when it opens."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlindsEntry
from .blind import Blind
from .const import OPEN_AT
from .entity import BlindEntity
from .settings import async_save

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BlindsEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One for each blind."""
    async_add_entities(OpenPosition(entry, blind) for blind in entry.runtime_data.blinds)


class OpenPosition(BlindEntity, NumberEntity):
    """The tilt that counts as open for this blind."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, entry: BlindsEntry, blind: Blind) -> None:
        super().__init__(blind, "open_position")
        self._entry = entry

    @property
    def native_value(self) -> int:
        """Percent of the tilt range."""
        return self.blind.settings[OPEN_AT]

    async def async_set_native_value(self, value: float) -> None:
        """Applies from the next time the blind opens."""
        async_save(self.hass, self._entry, self.blind, OPEN_AT, round(value))
        self.async_write_ha_state()
