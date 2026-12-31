"""Which way a blind closes."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlindsEntry
from .blind import Blind
from .const import CLOSE_AT
from .entity import BlindEntity
from .settings import async_save

PARALLEL_UPDATES = 0

# Which end is slats up depends on how the motor is mounted, so the ends go by their number.
OPTIONS = {"end_0": 0, "end_100": 100}


async def async_setup_entry(
    hass: HomeAssistant, entry: BlindsEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One for each blind."""
    async_add_entities(ClosingDirection(entry, blind) for blind in entry.runtime_data.blinds)


class ClosingDirection(BlindEntity, SelectEntity):
    """The end the blind goes to when it closes."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(OPTIONS)

    def __init__(self, entry: BlindsEntry, blind: Blind) -> None:
        super().__init__(blind, "closing_direction")
        self._entry = entry

    @property
    def current_option(self) -> str:
        """The end in use."""
        return "end_0" if self.blind.settings[CLOSE_AT] == 0 else "end_100"

    async def async_select_option(self, option: str) -> None:
        """Applies from the next time the blind closes."""
        async_save(self.hass, self._entry, self.blind, CLOSE_AT, OPTIONS[option])
        self.async_write_ha_state()
