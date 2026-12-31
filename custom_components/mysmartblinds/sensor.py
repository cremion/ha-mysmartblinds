"""Readings of a blind."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.components import bluetooth
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import BlindsEntry
from .blind import Blind
from .entity import BlindEntity
from .protocol import to_percent

PARALLEL_UPDATES = 0
# For the signal. It looks at what Home Assistant already heard, so it costs no battery.
SCAN_INTERVAL = timedelta(minutes=5)


@dataclass(frozen=True, kw_only=True)
class ReadingDescription(SensorEntityDescription):
    """Something the motor reports."""

    value: Callable[[Blind], float | int | datetime | None]


def _packet(field: str) -> Callable[[Blind], float | int | None]:
    return lambda blind: getattr(blind.sensors, field, None)


READINGS = (
    ReadingDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_packet("battery"),
    ),
    ReadingDescription(
        key="interior_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=_packet("interior_temperature"),
    ),
    ReadingDescription(
        key="battery_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_packet("battery_temperature"),
    ),
    ReadingDescription(
        key="light",
        state_class=SensorStateClass.MEASUREMENT,
        value=_packet("light"),
    ),
    ReadingDescription(
        key="reported_position",
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda blind: None if blind.reported is None else to_percent(blind.reported),
    ),
    ReadingDescription(
        key="last_read",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda blind: blind.last_read,
    ),
    # Their units are not known, so they start out hidden.
    *(
        ReadingDescription(
            key=key,
            state_class=SensorStateClass.MEASUREMENT,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            value=_packet(key),
        )
        for key in ("battery_voltage", "battery_charge", "solar_voltage")
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BlindsEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """The readings and the signal of each blind."""
    entities: list[SensorEntity] = []
    for blind in entry.runtime_data.blinds:
        entities.extend(Reading(blind, description) for description in READINGS)
        entities.extend((Signal(blind), HeardBy(blind)))
    async_add_entities(entities, update_before_add=True)


class Reading(BlindEntity, SensorEntity):
    """A value from the last time the motor was read."""

    entity_description: ReadingDescription

    def __init__(self, blind: Blind, description: ReadingDescription) -> None:
        super().__init__(blind, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """The time of the last read stays, however long ago it was."""
        if self.entity_description.key == "last_read":
            return self.blind.last_read is not None
        return self.blind.readings_valid

    @property
    def native_value(self) -> float | int | datetime | None:
        """As the motor last said."""
        return self.entity_description.value(self.blind)


class Signal(BlindEntity, SensorEntity):
    """How strongly the best adapter or proxy hears the blind."""

    _attr_should_poll = True
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, blind: Blind) -> None:
        super().__init__(blind, "signal")

    async def async_update(self) -> None:
        """From what Home Assistant heard last."""
        info = bluetooth.async_last_service_info(self.hass, self.blind.address, connectable=True)
        self._attr_native_value = info.rssi if info else None


class HeardBy(BlindEntity, SensorEntity):
    """Which adapter or proxy hears the blind best."""

    _attr_should_poll = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, blind: Blind) -> None:
        super().__init__(blind, "heard_by")

    async def async_update(self) -> None:
        """From what Home Assistant heard last."""
        info = bluetooth.async_last_service_info(self.hass, self.blind.address, connectable=True)
        scanner = bluetooth.async_scanner_by_source(self.hass, info.source) if info else None
        self._attr_native_value = scanner.name if scanner else None
