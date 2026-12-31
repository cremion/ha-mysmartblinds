"""List everything a motor offers over Bluetooth, to find out what else it can do.

Looks only: it reads, and asks for the updates a motor sends by itself. It writes no values.
"""

from __future__ import annotations

import asyncio
from typing import Any

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.exc import BleakError

from . import protocol

# For each value, and for the whole scan.
READ_TIMEOUT = 10
SCAN_TIMEOUT = 120
# How long to listen to what a motor sends by itself, and how many updates to keep of each kind.
LISTEN = 10
MAX_UPDATES = 5

# Firmware update services. They are listed, but nothing in them is touched.
_FIRMWARE = ("00001530-1212-efde-1523-785feabcd123", "0000fe59-0000-1000-8000-00805f9b34fb")
# Values that could tell whose motor this is: key, name, system ID, serial number.
_PRIVATE = (
    protocol.KEY,
    protocol.NAME,
    "00002a23-0000-1000-8000-00805f9b34fb",
    "00002a25-0000-1000-8000-00805f9b34fb",
)
# "Service changed" is for the adapter or proxy.
_NOT_OURS = "00002a05-0000-1000-8000-00805f9b34fb"

HIDDEN = "hidden"


async def async_scan(client: BleakClient, secrets: list[bytes]) -> dict[str, Any]:
    """What the motor offers. Values holding part of a secret are hidden.

    Keeps what it has if the connection drops or time runs out, and says so in "complete".
    """
    entries: list[dict[str, Any]] = []
    readable: list[tuple[BleakGATTCharacteristic, dict[str, Any]]] = []
    sending: list[tuple[BleakGATTCharacteristic, dict[str, Any]]] = []
    for service in client.services:
        for found in service.characteristics:
            entry: dict[str, Any] = {
                "service": service.uuid,
                "characteristic": found.uuid,
                "handle": found.handle,
                "allows": sorted(found.properties),
            }
            entries.append(entry)
            if service.uuid in _FIRMWARE:
                entry["value"] = "not touched"
            elif found.uuid in _PRIVATE:
                entry["value"] = HIDDEN
            else:
                if "read" in found.properties:
                    readable.append((found, entry))
                if found.uuid != _NOT_OURS and {"notify", "indicate"} & set(found.properties):
                    sending.append((found, entry))

    complete = False
    try:
        async with asyncio.timeout(SCAN_TIMEOUT):
            for found, entry in readable:
                await _read(client, found, entry, secrets)
            for found, entry in sending:
                await _listen(client, found, entry, secrets)
            if sending:
                await asyncio.sleep(LISTEN)
            complete = client.is_connected
    except TimeoutError:
        pass
    return {"complete": complete, "entries": entries}


async def _read(
    client: BleakClient, found: BleakGATTCharacteristic, entry: dict[str, Any], secrets: list[bytes]
) -> None:
    if not client.is_connected:
        return
    try:
        async with asyncio.timeout(READ_TIMEOUT):
            entry["value"] = _show(bytes(await client.read_gatt_char(found)), secrets)
    except (BleakError, TimeoutError) as err:
        entry["error"] = type(err).__name__


async def _listen(
    client: BleakClient, found: BleakGATTCharacteristic, entry: dict[str, Any], secrets: list[bytes]
) -> None:
    if not client.is_connected:
        return
    updates: list[str] = []

    def received(_: object, data: bytearray) -> None:
        if len(updates) < MAX_UPDATES:
            updates.append(_show(bytes(data), secrets))

    entry["updates"] = updates
    try:
        async with asyncio.timeout(READ_TIMEOUT):
            await client.start_notify(found, received)
    except (BleakError, TimeoutError) as err:
        entry["updates_error"] = type(err).__name__


def _show(data: bytes, secrets: list[bytes]) -> str:
    """The value in hex, or that it was hidden. Four bytes of a secret in a row are enough."""
    for secret in secrets:
        size = min(4, len(secret))
        if size and any(secret[at : at + size] in data for at in range(len(secret) - size + 1)):
            return HIDDEN
    return data.hex()
