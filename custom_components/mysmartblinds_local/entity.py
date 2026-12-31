"""What all entities of a blind share."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity

from .blind import Blind
from .const import DOMAIN, MANUFACTURER, MODEL


class BlindEntity(Entity):
    """An entity of one blind."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, blind: Blind, key: str) -> None:
        self.blind = blind
        self._attr_unique_id = f"{blind.id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, blind.id)},
            connections={(CONNECTION_BLUETOOTH, blind.address)},
            name=blind.name,
            manufacturer=MANUFACTURER,
            model=MODEL,
            suggested_area=blind.room or None,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the blind."""
        await super().async_added_to_hass()
        self.async_on_remove(self.blind.async_listen(self.async_write_ha_state))
