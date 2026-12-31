"""A stand-in motor. It behaves the way the README says a real one does."""

import base64
import json
from types import SimpleNamespace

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


DFU = "00001530-1212-efde-1523-785feabcd123"


def _entry(handle, uuid, *allows):
    return SimpleNamespace(handle=handle, uuid=uuid, properties=list(allows))


def _services():
    return [
        SimpleNamespace(uuid=_uuid("1400"), characteristics=[
            _entry(1, _uuid("1401"), "read", "write"),
            _entry(3, _uuid("1402"), "read", "indicate"),
            _entry(5, _uuid("1403"), "read", "write"),
            _entry(7, _uuid("1404"), "read"),
            _entry(9, _uuid("1405"), "read"),
            _entry(11, _uuid("1406"), "write"),
            _entry(13, _uuid("1409"), "read", "write"),
            _entry(15, _uuid("1651"), "indicate"),
        ]),
        SimpleNamespace(uuid=DFU, characteristics=[
            _entry(17, "00001531-1212-efde-1523-785feabcd123", "write", "notify"),
            _entry(19, "00001534-1212-efde-1523-785feabcd123", "read"),
        ]),
    ]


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
        self.services = _services()
        self.writes = []
        self.touched = []
        # Handles that refuse to be read, and one that ends the connection.
        self.refuses = {}
        self.drops_at = None

    @property
    def is_connected(self):
        return self.connected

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
        self.writes.append(uuid)
        if uuid == _uuid("1409"):
            self.unlocked = bytes(data) == KEY
        elif uuid == _uuid("1403"):
            assert self.unlocked, "moved without the key"
            self.position = data[0]
            self.moves.append(data[0])
        else:
            raise AssertionError(uuid)

    async def read_gatt_char(self, which):
        assert self.unlocked, "read without the key"
        uuid = getattr(which, "uuid", which)
        self.touched.append(uuid)
        if uuid == self.drops_at:
            self.connected = False
        if uuid in self.refuses or not self.connected:
            raise BleakError("refused")
        return bytearray({
            _uuid("1403"): bytes([self.position]),
            _uuid("1402"): bytes.fromhex("0000040019"),
            _uuid("1404"): bytes.fromhex("0102"),
            # Holds the address, back to front
            _uuid("1405"): b"\x07" + bytes(reversed(bytes.fromhex(ADDRESS.replace(":", "")))),
        }[uuid])

    async def start_notify(self, which, received):
        assert self.unlocked
        uuid = getattr(which, "uuid", which)
        self.touched.append(uuid)
        if uuid == _uuid("1651") and self.packet:
            received(None, bytearray(self.packet))
