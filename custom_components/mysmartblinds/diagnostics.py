"""A download for bug reports. Never holds a key."""

from __future__ import annotations

from typing import Any

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from . import BlindsEntry
from .const import CONF_BLINDS, CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BlindsEntry
) -> dict[str, Any]:
    """What was heard from each blind. Blinds go by number, not by name or address."""
    return {
        "blinds_in_backup": len(entry.data[CONF_BLINDS]),
        "poll_minutes": entry.options.get(CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES),
        "blinds": [
            {
                "number": number,
                "heard_by": [
                    {"scanner": found.scanner.name, "rssi": found.advertisement.rssi}
                    for found in bluetooth.async_scanner_devices_by_address(
                        hass, blind.address, connectable=True
                    )
                ],
                "commanded": blind.commanded,
                "reported": blind.reported,
                "raw": blind.raw,
                "last_read": blind.last_read.isoformat() if blind.last_read else None,
                "failed_reads": blind.failed_reads,
                "last_error": (blind.last_error or "").replace(blind.address, "**") or None,
                "settings": blind.settings,
                "scans": blind.scans,
            }
            for number, blind in enumerate(entry.runtime_data.blinds, 1)
        ],
    }
