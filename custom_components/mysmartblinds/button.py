"""Read a blind right now."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlindsEntry
from .blind import Blind, BlindError
from .const import DOMAIN
from .entity import BlindEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BlindsEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One button for each blind."""
    async_add_entities(ReadButton(blind) for blind in entry.runtime_data.blinds)


class ReadButton(BlindEntity, ButtonEntity):
    """Asks the motor for its readings. Doesn't move it."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, blind: Blind) -> None:
        super().__init__(blind, "read")

    async def async_press(self) -> None:
        """Read, and say so if it fails."""
        try:
            await self.blind.async_read()
        except BlindError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="read_failed",
                translation_placeholders={"name": self.blind.name, "error": str(err)},
            ) from err
