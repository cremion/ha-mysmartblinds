"""Control first-generation MySmartBlinds tilt motors over Bluetooth."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.sun import is_up

from .blind import Blind, BlindError
from .const import CONF_BLINDS, CONF_ENABLED, CONF_POLL_MINUTES, CONF_SETTINGS
from .const import DEFAULT_POLL_MINUTES, DOMAIN

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.COVER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]

# Sessions at the same time, for all blinds together. A proxy has 3 connections by default, and
# all blinds may be behind the same one.
MAX_SESSIONS = 3

# After a start, proxies need a moment to connect and hear the blinds.
FIRST_READ = 60


@dataclass
class Blinds:
    """The blinds of the entry."""

    blinds: list[Blind]
    reading: bool = field(default=False)

    async def async_read_all(self) -> None:
        """Read every blind. Skipped while the round before is still busy."""
        if self.reading:
            return
        self.reading = True
        try:
            await asyncio.gather(*(self._read(blind) for blind in self.blinds))
        finally:
            self.reading = False

    async def _read(self, blind: Blind) -> None:
        try:
            await blind.async_read()
        except BlindError as err:
            # Shown by the entities and in the diagnostics. A blind out of reach is no news for
            # the log every half hour.
            _LOGGER.debug("Could not read %s: %s", blind.name, err)


type BlindsEntry = ConfigEntry[Blinds]


async def async_setup_entry(hass: HomeAssistant, entry: BlindsEntry) -> bool:
    """Create the blinds and start reading them."""
    slots = asyncio.Semaphore(MAX_SESSIONS)
    enabled = entry.options[CONF_ENABLED]
    settings = entry.options.get(CONF_SETTINGS, {})
    blinds = Blinds(
        [
            Blind(hass, blind, settings.get(blind["id"], {}), slots)
            for blind in entry.data[CONF_BLINDS]
            if blind["id"] in enabled
        ]
    )
    entry.runtime_data = blinds
    _remove_devices_left_out(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    minutes = entry.options.get(CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES)
    if minutes:

        @callback
        def read(_: datetime | None = None) -> None:
            # At night there is nothing to learn, and every read costs some battery.
            if is_up(hass):
                entry.async_create_background_task(hass, blinds.async_read_all(), f"{DOMAIN} read")

        entry.async_on_unload(async_track_time_interval(hass, read, timedelta(minutes=minutes)))
        entry.async_on_unload(async_call_later(hass, FIRST_READ, read))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BlindsEntry) -> bool:
    """Remove the entities."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


@callback
def _remove_devices_left_out(hass: HomeAssistant, entry: BlindsEntry) -> None:
    registry = dr.async_get(hass)
    keep = {(DOMAIN, blind.id) for blind in entry.runtime_data.blinds}
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if not device.identifiers & keep:
            registry.async_remove_device(device.id)
