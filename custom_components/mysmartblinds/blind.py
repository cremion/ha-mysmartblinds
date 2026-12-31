"""One blind: short Bluetooth sessions, one at a time.

Every session connects, sends the key, does its work and disconnects. A motor accepts a single
connection, and a proxy has only a few, so none is ever kept open.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak.exc import BleakCharacteristicNotFoundError, BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.util import dt as dt_util

from . import protocol
from .const import CLOSE_AT, DEFAULT_CLOSE_AT, DEFAULT_OPEN_AT, OPEN_AT
from .scan import async_scan

_LOGGER = logging.getLogger(__name__)

# Waits between the tries of a move.
RETRY_DELAYS = (3, 8, 15)
# How long a motor gets to send its sensor packet after being asked.
SENSOR_TIMEOUT = 6
# Before hanging up, so that the motor can start on what it was told.
SETTLE = 0.5
# After this many failed reads in a row, the old readings no longer count.
MAX_FAILED_READS = 3
# Kept for comparing: what a value means shows in what changes it.
MAX_SCANS = 5


class BlindError(Exception):
    """The motor could not be reached or did not cooperate."""


class Blind:
    """A motor and what is known about it."""

    def __init__(
        self,
        hass: HomeAssistant,
        blind: dict[str, str],
        settings: dict[str, int],
        slots: asyncio.Semaphore,
    ) -> None:
        self.hass = hass
        self.id = blind["id"]
        self.name = blind["name"]
        self.room = blind["room"]
        self.address = blind["address"]
        self._key = bytes.fromhex(blind["key"])
        self.settings = {OPEN_AT: DEFAULT_OPEN_AT, CLOSE_AT: DEFAULT_CLOSE_AT, **settings}
        # Shared by all blinds: a proxy takes few connections at a time.
        self._slots = slots
        self._lock = asyncio.Lock()
        self._newest_move = 0
        self._listeners: list[CALLBACK_TYPE] = []

        # Where the last accepted command sent it. Not measured.
        self.commanded: int | None = None
        # What the motor says. Whether that is measured is not known.
        self.reported: int | None = None
        self.sensors: protocol.Sensors | None = None
        self.status: protocol.Status | None = None
        self.last_read: datetime | None = None
        self.failed_reads = 0
        self.last_error: str | None = None
        # The packets as received, for the diagnostics.
        self.raw: dict[str, str] = {}
        self.scans: list[dict[str, Any]] = []

    @property
    def readings_valid(self) -> bool:
        """Whether the last readings are recent enough to show."""
        return self.last_read is not None and self.failed_reads < MAX_FAILED_READS

    @callback
    def async_listen(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call the listener on every change. Returns what stops it."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    async def async_move(self, position: int) -> None:
        """Send the blind to a position on the motor's scale.

        Returns once the motor has accepted it, which is before the blind gets there. A newer
        move replaces this one, also while it waits or retries.
        """
        self._newest_move += 1
        this_move = self._newest_move

        async def move(client: BleakClient) -> None:
            if this_move != self._newest_move:
                return
            await client.write_gatt_char(protocol.POSITION, bytes([position]), response=True)
            self.commanded = position

        for delay in (*RETRY_DELAYS, None):
            async with self._lock:
                if this_move != self._newest_move:
                    return
                try:
                    await self._session(move)
                except BlindError as err:
                    self.last_error = str(err)
                    if delay is None:
                        self._changed()
                        raise
                    _LOGGER.debug("%s: %s. Trying again in %s s", self.name, err, delay)
                else:
                    self.last_error = None
                    self._changed()
                    return
            await asyncio.sleep(delay)

    async def async_read(self) -> None:
        """Ask the motor for its position, charging and sensors."""
        async with self._lock:
            try:
                await self._session(self._read)
            except BlindError as err:
                self.failed_reads += 1
                self.last_error = str(err)
                raise
            else:
                self.failed_reads = 0
                self.last_error = None
                self.last_read = dt_util.utcnow()
            finally:
                self._changed()

    async def async_scan(self) -> None:
        """List everything the motor offers. The result is in the diagnostics."""
        address = bytes.fromhex(self.id)
        secrets = [self._key, address, address[::-1], self.name.encode(), self.room.encode()]

        async def scan(client: BleakClient) -> None:
            result = await async_scan(client, secrets)
            self.scans.append({"time": dt_util.utcnow().isoformat(), **result})
            del self.scans[:-MAX_SCANS]

        async with self._lock:
            await self._session(scan)
        if not self.scans[-1]["complete"]:
            raise BlindError("the scan stopped early. What it found is in the diagnostics")

    async def _read(self, client: BleakClient) -> None:
        position = bytes(await client.read_gatt_char(protocol.POSITION))
        self.reported = protocol.parse_position(position)
        status = bytes(await client.read_gatt_char(protocol.STATUS))
        self.status = protocol.parse_status(status)
        self.raw = {"position": position.hex(), "status": status.hex()}

        # The motor sends its sensor packet by itself once it is listened to.
        packet: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()

        def received(_: object, data: bytearray) -> None:
            if not packet.done():
                packet.set_result(bytes(data))

        await client.start_notify(protocol.SENSORS, received)
        try:
            async with asyncio.timeout(SENSOR_TIMEOUT):
                sensors = await packet
        except TimeoutError as err:
            raise BlindError("the motor sent no sensor packet") from err
        self.raw["sensors"] = sensors.hex()
        if (parsed := protocol.parse_sensors(sensors)) is None:
            raise BlindError("the motor sent a sensor packet that can't be right")
        self.sensors = parsed

    async def _session(self, work: Callable[[BleakClient], Awaitable[None]]) -> None:
        async with self._slots:
            device = self._device()
            if device is None:
                raise BlindError("no Bluetooth adapter or proxy in range hears the blind")
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    self.name,
                    max_attempts=2,
                    ble_device_callback=lambda: self._device() or device,
                )
                try:
                    await client.write_gatt_char(protocol.KEY, self._key, response=True)
                    await work(client)
                    await asyncio.sleep(SETTLE)
                except BleakCharacteristicNotFoundError:
                    # The remembered layout of the motor may be out of date.
                    await client.clear_cache()
                    raise
                finally:
                    await self._hang_up(client)
            except TimeoutError as err:
                raise BlindError("the motor did not answer in time") from err
            except BleakError as err:
                raise BlindError(f"Bluetooth error: {err or type(err).__name__}") from err

    async def _hang_up(self, client: BleakClient) -> None:
        # The work is done or has failed already, so trouble here changes neither.
        try:
            await client.disconnect()
        except (BleakError, TimeoutError) as err:
            _LOGGER.debug("%s: could not disconnect cleanly: %s", self.name, err)

    def _device(self) -> BLEDevice | None:
        return bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
