"""The motor's language and the app's backup. Needs only Python:

    python3 -I -W error tests/test_protocol.py
"""

import base64
import importlib.util
import json
import sys
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "custom_components/mysmartblinds_local/protocol.py"
spec = importlib.util.spec_from_file_location("protocol", PATH)
protocol = sys.modules["protocol"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)


def encoded(data):
    return base64.b64encode(bytes(data)).decode()


def blind(name="Left", address=(0x01, 2, 3, 4, 5, 0xC6), key=(1, 2, 3, 4, 5, 6)):
    return {
        "id": "x", "name": name,
        "encodedMacAddress": encoded(address), "encodedPasskey": encoded(key),
    }


def backup(*blinds, room="Office"):
    return json.dumps({"user": {"rooms": [{"name": room, "blinds": list(blinds)}]}})


class Backup(unittest.TestCase):
    def reason(self, text):
        with self.assertRaises(protocol.BackupError) as caught:
            protocol.parse_backup(text)
        return caught.exception

    def test_a_blind(self):
        self.assertEqual(
            protocol.parse_backup(backup(blind(" Left "))),
            [{"id": "c60504030201", "name": "Left", "room": "Office",
              "address": "C6:05:04:03:02:01", "key": "010203040506"}],
        )

    def test_more_than_ten_blinds(self):
        blinds = [blind(str(n), (n, 0, 0, 0, 0, 0xC0)) for n in range(12)]
        self.assertEqual(len(protocol.parse_backup(backup(*blinds))), 12)

    def test_missing_names(self):
        found = protocol.parse_backup(backup(blind(None), room=None))[0]
        self.assertEqual((found["name"], found["room"]), ("Blind 1", ""))

    def test_not_a_backup(self):
        for text in ("", "nope", "[]", "{}", "null", '{"user": null}', '{"user": {"rooms": 5}}',
                     '{"user": {"rooms": [5]}}', '{"user": {"rooms": [{"blinds": [5]}]}}', b"\xff\xfe\x00"):
            with self.subTest(text):
                self.assertEqual(self.reason(text).reason, "not_a_backup")

    def test_no_blinds(self):
        self.assertEqual(self.reason(backup()).reason, "no_blinds")
        self.assertEqual(self.reason('{"user": {"rooms": [{"blinds": null}]}}').reason, "no_blinds")

    def test_unreadable_blind_is_named(self):
        for broken in (blind(key=(1, 2)), blind(address=(1,)), blind() | {"encodedPasskey": None},
                       blind() | {"encodedPasskey": "!!"}):
            error = self.reason(backup(broken))
            self.assertEqual((error.reason, error.blind), ("bad_blind", "Left"))

    def test_same_address_twice(self):
        self.assertEqual(self.reason(backup(blind(), blind("Right"))).blind, "Right")

    def test_errors_never_hold_a_key(self):
        text = str(self.reason(backup(blind(key=(0xAB,) * 7))))
        self.assertNotIn(encoded((0xAB,) * 7), text)


class Packets(unittest.TestCase):
    def test_scale(self):
        self.assertEqual([protocol.to_motor(p) for p in (-5, 0, 50, 100, 120)], [0, 0, 100, 200, 200])
        self.assertTrue(all(protocol.to_percent(protocol.to_motor(p)) == p for p in range(101)))

    def test_position(self):
        self.assertEqual(protocol.parse_position(b"\x63"), 99)
        self.assertIsNone(protocol.parse_position(b"\xff"))
        self.assertIsNone(protocol.parse_position(b""))

    def test_status(self):
        self.assertEqual(protocol.parse_status(bytes.fromhex("0000040019")), protocol.Status(True, False))
        self.assertEqual(protocol.parse_status(bytes.fromhex("00000800")), protocol.Status(False, True))
        self.assertIsNone(protocol.parse_status(b"\xff" * 4))
        self.assertIsNone(protocol.parse_status(b"\x00"))

    def test_sensors(self):
        packet = bytes([87, 0]) + b"".join(
            n.to_bytes(2, "little", signed=n < 0) for n in (4100, 900, 5200, 312, -45, 40000)
        )
        self.assertEqual(
            protocol.parse_sensors(packet), protocol.Sensors(87, 4100, 900, 5200, 31.2, -4.5, 40000)
        )
        self.assertIsNone(protocol.parse_sensors(packet[:13]))
        self.assertIsNone(protocol.parse_sensors(b"\xff" * 14))


if __name__ == "__main__":
    unittest.main()
