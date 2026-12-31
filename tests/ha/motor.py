"""A stand-in motor. It behaves the way the README says a real one does."""

import base64
import json

from bleak.exc import BleakError

ADDRESS = "C6:05:04:03:02:01"
OTHER = "C6:05:04:03:02:02"
KEY = bytes(range(1, 7))


def _uuid(short):
    return f"0000{short}-1212-efde-1600-785feabcd123"


def sensor_packet(battery=87, interior=312):
    return bytes([battery, 0]) + b"".join(
        n.to_bytes(2, "little") for n in (4100, 900, 5200, interior, 250, 875)
    )


def backup(*addresses):
    """The app's backup with these blinds, all in the office."""
    names = ("Left", "Right", "Middle")
    blinds = [
        {
            "id": str(n),
            "name": names[n],
            "encodedMacAddress": base64.b64encode(
                bytes(reversed(bytes.fromhex(address.replace(":", ""))))
            ).decode(),
            "encodedPasskey": base64.b64encode(KEY).decode(),
        }
        for n, address in enumerate(addresses)
    ]
    return json.dumps({"user": {"rooms": [{"name": "Office", "blinds": blinds}]}})


class Motor:
    """Refuses everything until it has its key, and a second connection at any time."""

    def __init__(self):
        self.position = 100
        self.moves = []
        self.sessions = 0
        self.connected = False
        self.unlocked = False
        self.failures = 0
        self.rude = False
        self.packet = sensor_packet()
        # Set to hold a session open just after it connects.
        self.gate = None

    async def connect(self):
        if self.connected:
            raise AssertionError("a second connection to the same motor")
        self.sessions += 1
        if self.failures:
            self.failures -= 1
            raise BleakError("no answer")
        self.connected = True
        self.unlocked = False
        if self.gate:
            await self.gate.wait()
        return self

    async def disconnect(self):
        self.connected = False
        if self.rude:
            raise BleakError("already gone")

    async def write_gatt_char(self, uuid, data, response=None):
        assert response, "writes must be confirmed"
        if uuid == _uuid("1409"):
            self.unlocked = bytes(data) == KEY
        elif uuid == _uuid("1403"):
            assert self.unlocked, "moved without the key"
            self.position = data[0]
            self.moves.append(data[0])
        else:
            raise AssertionError(uuid)

    async def read_gatt_char(self, uuid):
        assert self.unlocked, "read without the key"
        return bytearray({_uuid("1403"): bytes([self.position]),
                          _uuid("1402"): bytes.fromhex("0000040019")}[uuid])

    async def start_notify(self, uuid, received):
        assert self.unlocked and uuid == _uuid("1651")
        if self.packet:
            received(None, bytearray(self.packet))
