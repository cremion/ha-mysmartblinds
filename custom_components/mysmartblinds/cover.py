"""The blind itself."""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_CURRENT_TILT_POSITION,
    ATTR_TILT_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import BlindsEntry
from .blind import Blind, BlindError
from .const import CLOSE_AT, DOMAIN, OPEN_AT
from .entity import BlindEntity
from .protocol import to_motor, to_percent

# The blinds limit themselves.
PARALLEL_UPDATES = 0

# This close to either end counts as closed.
CLOSED_WITHIN = 5


async def async_setup_entry(
    hass: HomeAssistant, entry: BlindsEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One cover for each blind."""
    async_add_entities(BlindCover(blind) for blind in entry.runtime_data.blinds)


class BlindCover(BlindEntity, CoverEntity, RestoreEntity):
    """Tilts the slats: 0 and 100 are closed in opposite directions, and 50 is flat."""

    _attr_name = None
    _attr_device_class = CoverDeviceClass.BLIND
    # The position is where the blind was sent, not where it was seen.
    _attr_assumed_state = True
    _attr_supported_features = (
        CoverEntityFeature.OPEN_TILT
        | CoverEntityFeature.CLOSE_TILT
        | CoverEntityFeature.SET_TILT_POSITION
    )

    def __init__(self, blind: Blind) -> None:
        super().__init__(blind, "blind")

    async def async_added_to_hass(self) -> None:
        """Remember the position over a restart."""
        await super().async_added_to_hass()
        if self.blind.commanded is None and (last := await self.async_get_last_state()):
            tilt = last.attributes.get(ATTR_CURRENT_TILT_POSITION)
            if isinstance(tilt, int | float):
                self.blind.commanded = to_motor(tilt)

    @property
    def current_cover_tilt_position(self) -> int | None:
        """Percent of the tilt range."""
        return None if self.blind.commanded is None else to_percent(self.blind.commanded)

    @property
    def is_closed(self) -> bool | None:
        """Closed in either direction."""
        if (tilt := self.current_cover_tilt_position) is None:
            return None
        return tilt <= CLOSED_WITHIN or tilt >= 100 - CLOSED_WITHIN

    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        """Go to the blind's own open position."""
        await self._move(self.blind.settings[OPEN_AT])

    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        """Close in the direction chosen for the blind."""
        await self._move(self.blind.settings[CLOSE_AT])

    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        """Go to any position."""
        await self._move(kwargs[ATTR_TILT_POSITION])

    async def _move(self, percent: float) -> None:
        try:
            await self.blind.async_move(to_motor(percent))
        except BlindError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="move_failed",
                translation_placeholders={"name": self.blind.name, "error": str(err)},
            ) from err
