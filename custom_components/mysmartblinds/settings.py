"""Settings of one blind, kept in the entry's options."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback

from . import BlindsEntry
from .blind import Blind
from .const import CONF_SETTINGS


@callback
def async_save(hass: HomeAssistant, entry: BlindsEntry, blind: Blind, key: str, value: int) -> None:
    """Change a setting. It applies from the next move."""
    blind.settings[key] = value
    settings = entry.options.get(CONF_SETTINGS, {})
    hass.config_entries.async_update_entry(
        entry,
        options={**entry.options, CONF_SETTINGS: {**settings, blind.id: dict(blind.settings)}},
    )
