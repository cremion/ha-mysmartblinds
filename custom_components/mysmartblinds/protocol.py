"""What first-generation MySmartBlinds motors understand. No Bluetooth and no Home Assistant here.

The layout comes from other people's work on their own motors; see the credits in the README.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from typing import Any


def _uuid(short: str) -> str:
    return f"0000{short}-1212-efde-1600-785feabcd123"


NAME = _uuid("1401")
STATUS = _uuid("1402")
POSITION = _uuid("1403")
KEY = _uuid("1409")
SENSORS = _uuid("1651")

# The motor's own scale. Both ends are closed, in opposite directions, and the middle is flat.
POSITION_MAX = 200

_SOLAR = 0x00040000
_USB = 0x00080000


class BackupError(Exception):
    """The file can't be used. `reason` is a key in the translations."""

    def __init__(self, reason: str, blind: str = "") -> None:
        super().__init__(f"{reason}: {blind}" if blind else reason)
        self.reason = reason
        self.blind = blind


@dataclass(frozen=True)
class Sensors:
    """One sensor packet. Only the battery's percentage has a confirmed unit."""

    battery: int
    battery_voltage: int
    battery_charge: int
    solar_voltage: int
    interior_temperature: float
    battery_temperature: float
    light: int


@dataclass(frozen=True)
class Status:
    """How the motor is being charged."""

    solar_charging: bool
    usb_charging: bool


def to_motor(percent: float) -> int:
    """0-100 percent of the tilt range, on the motor's scale."""
    return max(0, min(POSITION_MAX, round(percent * POSITION_MAX / 100)))


def to_percent(position: int) -> int:
    """The motor's scale, in percent of the tilt range."""
    return round(position * 100 / POSITION_MAX)


def parse_position(data: bytes) -> int | None:
    """The position a motor reports, on its own scale. None if it reports nothing usable."""
    return data[0] if data and data[0] <= POSITION_MAX else None


def parse_status(data: bytes) -> Status | None:
    """None if the motor sent nothing usable, such as all ones."""
    if len(data) < 4 or data[:4] == b"\xff\xff\xff\xff":
        return None
    flags = int.from_bytes(data[:4], "little")
    return Status(solar_charging=bool(flags & _SOLAR), usb_charging=bool(flags & _USB))


def parse_sensors(data: bytes) -> Sensors | None:
    """None if the packet is too short or its battery percentage is impossible."""
    if len(data) < 14 or data[0] > 100:
        return None

    def number(at: int, signed: bool = False) -> int:
        return int.from_bytes(data[at : at + 2], "little", signed=signed)

    return Sensors(
        battery=data[0],
        battery_voltage=number(2),
        battery_charge=number(4),
        solar_voltage=number(6),
        interior_temperature=number(8, signed=True) / 10,
        battery_temperature=number(10, signed=True) / 10,
        light=number(12),
    )


def _six_bytes(value: Any) -> bytes | None:
    try:
        data = base64.b64decode(value, validate=True)
    except (TypeError, ValueError, binascii.Error):
        return None
    return data if len(data) == 6 else None


def parse_backup(text: str | bytes) -> list[dict[str, str]]:
    """The blinds in a backup from the MySmartBlinds app: id, name, room, address and key.

    A blind that can't be read stops the import, so that none goes missing unnoticed.
    """
    try:
        backup = json.loads(text)
        rooms = backup["user"]["rooms"]
        found = [(room, blind) for room in rooms for blind in room.get("blinds") or []]
    except (ValueError, KeyError, TypeError, AttributeError) as err:
        raise BackupError("not_a_backup") from err
    blinds: list[dict[str, str]] = []
    for room, blind in found:
        if not isinstance(blind, dict):
            raise BackupError("not_a_backup")
        name = str(blind.get("name") or "").strip() or f"Blind {len(blinds) + 1}"
        address = _six_bytes(blind.get("encodedMacAddress"))
        key = _six_bytes(blind.get("encodedPasskey"))
        if address is None or key is None:
            raise BackupError("bad_blind", name)
        # The backup holds the address back to front.
        mac = ":".join(f"{byte:02X}" for byte in reversed(address))
        if any(other["address"] == mac for other in blinds):
            raise BackupError("duplicate_blind", name)
        blinds.append(
            {
                # The address never changes, and the app's own id may be missing.
                "id": mac.replace(":", "").lower(),
                "name": name,
                "room": str(room.get("name") or "").strip(),
                "address": mac,
                "key": key.hex(),
            }
        )
    if not blinds:
        raise BackupError("no_blinds")
    return blinds
