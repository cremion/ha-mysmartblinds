"""The integration inside a real Home Assistant, with stand-in motors."""

import asyncio
import json
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry, device_registry, entity_registry
from homeassistant.util import dt as dt_util
from motor import ADDRESS, DFU, KEY, OTHER, Motor, _uuid, backup, sensor_packet
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

import custom_components.mysmartblinds as integration
from custom_components.mysmartblinds import blind as blind_module
from custom_components.mysmartblinds import config_flow, protocol
from custom_components.mysmartblinds import scan as scan_module
from custom_components.mysmartblinds.const import DOMAIN
from custom_components.mysmartblinds.diagnostics import async_get_config_entry_diagnostics

LEFT = "c60504030201"
RIGHT = "c60504030202"


@pytest.fixture(autouse=True)
def motors(enable_custom_integrations):
    """Two motors in range, no real Bluetooth, no waiting, and daylight."""
    motors = {ADDRESS: Motor(), OTHER: Motor()}

    async def connect(client_class, device, name, **kwargs):
        return await motors[device.address].connect()

    def device(hass, address, connectable):
        return SimpleNamespace(address=address) if address in motors else None

    def heard(hass, address, connectable):
        return SimpleNamespace(rssi=-61, source="proxy") if address in motors else None

    def scanners(hass, address, connectable):
        return [SimpleNamespace(scanner=SimpleNamespace(name="Kitchen proxy"),
                                advertisement=SimpleNamespace(rssi=-61))]

    bluetooth = blind_module.bluetooth
    with (
        patch("homeassistant.setup._async_process_dependencies", return_value=[]),
        patch.object(blind_module, "establish_connection", connect),
        patch.object(blind_module, "RETRY_DELAYS", (0, 0, 0)),
        patch.object(blind_module, "SETTLE", 0),
        patch.object(blind_module, "SENSOR_TIMEOUT", 0.05),
        patch.object(scan_module, "LISTEN", 0),
        patch.object(bluetooth, "async_ble_device_from_address", device),
        patch.object(bluetooth, "async_last_service_info", heard),
        patch.object(bluetooth, "async_scanner_by_source",
                     lambda hass, source: SimpleNamespace(name="Kitchen proxy")),
        patch.object(bluetooth, "async_scanner_devices_by_address", scanners),
        patch.object(integration, "is_up", return_value=True) as sun,
    ):
        motors["sun"] = sun
        yield motors


@pytest.fixture
def upload(tmp_path):
    """Stands in for uploading a file in the browser: takes its content, gives its id."""
    files = {}

    @contextmanager
    def uploaded(hass, file_id):
        if file_id not in files:
            raise ValueError("File does not exist")
        path = tmp_path / "backup.json"
        path.write_text(files.pop(file_id))
        yield path

    def add(content):
        file_id = str(uuid4())
        if content is not None:
            files[file_id] = content
        return file_id

    with patch.object(config_flow, "process_uploaded_file", uploaded):
        yield add


async def set_up(hass, *addresses, **options):
    blinds = protocol.parse_backup(backup(*(addresses or (ADDRESS, OTHER))))
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, data={"blinds": blinds},
        options={"enabled": [b["id"] for b in blinds], "poll_minutes": 30, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def entity(hass, platform, key, blind=LEFT):
    return entity_registry.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{blind}_{key}")


def state(hass, platform, key, blind=LEFT):
    return hass.states.get(entity(hass, platform, key, blind))


async def call(hass, platform, service, key, blind=LEFT, **data):
    await hass.services.async_call(
        platform, service, {"entity_id": entity(hass, platform, key, blind), **data}, blocking=True
    )


async def pass_time(hass, **delta):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(**delta))
    await hass.async_block_till_done(wait_background_tasks=True)


async def upload_backup(hass, file_id, source="user", **context):
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": source, **context})
    return await hass.config_entries.flow.async_configure(form["flow_id"], {"backup": file_id})


# Setup screens


async def test_setup_with_one_of_two_blinds(hass, upload, motors):
    form = await upload_backup(hass, upload(backup(ADDRESS, OTHER)))
    assert form["step_id"] == "blinds"
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"enabled": [LEFT]})
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert state(hass, "cover", "blind")
    assert entity(hass, "cover", "blind", RIGHT) is None
    await pass_time(hass, minutes=2)
    assert motors[ADDRESS].sessions == 1
    assert motors[OTHER].sessions == 0
    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert again["reason"] == "single_instance_allowed"


@pytest.mark.parametrize(
    ("content", "error"),
    [("nope", "not_a_backup"), (backup(), "no_blinds"), (None, "upload_failed"),
     (backup(ADDRESS, ADDRESS), "duplicate_blind")],
    ids=["other file", "empty", "lost", "same address twice"],
)
async def test_a_bad_file_can_be_replaced(hass, upload, content, error):
    form = await upload_backup(hass, upload(content))
    assert form["errors"] == {"backup": error}
    form = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"backup": upload(backup(ADDRESS))}
    )
    assert form["step_id"] == "blinds"
    form = await hass.config_entries.flow.async_configure(form["flow_id"], {"enabled": []})
    assert form["errors"] == {"enabled": "choose_one"}


async def test_many_motors_are_discovered_once(hass):
    results = [
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "bluetooth"}, data=SimpleNamespace(address=address)
        )
        for address in (ADDRESS, OTHER)
    ]
    assert results[0]["type"] == "form"
    assert results[1]["reason"] == "already_in_progress"


async def test_a_newer_backup_keeps_settings(hass, upload):
    entry = await set_up(hass, ADDRESS)
    await call(hass, "number", "set_value", "open_position", value=40)
    form = await upload_backup(hass, upload(backup(ADDRESS, OTHER)), "reconfigure", entry_id=entry.entry_id)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert state(hass, "cover", "blind", RIGHT)
    assert state(hass, "number", "open_position").state == "40"


async def test_options_remove_a_blind_and_keep_settings(hass):
    entry = await set_up(hass)
    await call(hass, "select", "select_option", "closing_direction", option="end_0")
    form = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"enabled": [LEFT], "poll_minutes": "0"}
    )
    await hass.async_block_till_done()
    devices = device_registry.async_entries_for_config_entry(
        device_registry.async_get(hass), entry.entry_id
    )
    assert [device.name for device in devices] == ["Left"]
    assert state(hass, "select", "closing_direction").state == "end_0"


# Moving


async def test_moves(hass, motors):
    await set_up(hass)
    cover = state(hass, "cover", "blind")
    assert cover.state == "unknown"
    assert cover.attributes["assumed_state"] is True
    await call(hass, "cover", "close_cover_tilt", "blind")
    assert state(hass, "cover", "blind").state == "closed"
    await call(hass, "cover", "open_cover_tilt", "blind")
    assert state(hass, "cover", "blind").state == "open"
    await call(hass, "cover", "set_cover_tilt_position", "blind", tilt_position=30)
    assert state(hass, "cover", "blind").attributes["current_tilt_position"] == 30
    assert motors[ADDRESS].moves == [200, 100, 60]
    assert motors[OTHER].moves == []
    assert not motors[ADDRESS].connected


async def test_own_open_position_and_closing_direction(hass, motors):
    entry = await set_up(hass)
    await call(hass, "number", "set_value", "open_position", value=40)
    await call(hass, "select", "select_option", "closing_direction", option="end_0")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await call(hass, "cover", "open_cover_tilt", "blind")
    await call(hass, "cover", "close_cover_tilt", "blind")
    await call(hass, "cover", "open_cover_tilt", "blind", RIGHT)
    assert motors[ADDRESS].moves == [80, 0]
    assert motors[OTHER].moves == [100]


async def test_a_move_is_retried(hass, motors):
    await set_up(hass)
    motors[ADDRESS].failures = 3
    await call(hass, "cover", "close_cover_tilt", "blind")
    assert motors[ADDRESS].moves == [200]


async def test_trouble_while_hanging_up_does_not_undo_a_move(hass, motors):
    await set_up(hass)
    motors[ADDRESS].rude = True
    await call(hass, "cover", "close_cover_tilt", "blind")
    assert motors[ADDRESS].moves == [200]
    assert state(hass, "cover", "blind").state == "closed"


async def test_a_failed_move_is_reported_and_changes_nothing(hass, motors):
    entry = await set_up(hass)
    await call(hass, "cover", "open_cover_tilt", "blind")
    motors[ADDRESS].failures = 99
    with pytest.raises(HomeAssistantError, match="Left"):
        await call(hass, "cover", "close_cover_tilt", "blind")
    assert state(hass, "cover", "blind").state == "open"
    assert entry.runtime_data.blinds[0].last_error


async def test_a_blind_nobody_hears(hass, motors):
    await set_up(hass)
    del motors[ADDRESS]
    with pytest.raises(HomeAssistantError, match="hears the blind"):
        await call(hass, "cover", "close_cover_tilt", "blind")


async def test_the_newest_move_wins(hass, motors):
    entry = await set_up(hass)
    motor, blind = motors[ADDRESS], entry.runtime_data.blinds[0]
    motor.gate = asyncio.Event()
    moves = []
    for position in (20, 80, 140):
        moves.append(hass.async_create_task(blind.async_move(position)))
        await asyncio.sleep(0.01)
    motor.gate.set()
    await asyncio.gather(*moves)
    assert motor.moves == [140]
    assert blind.commanded == 140


async def test_no_more_than_three_sessions_at_once(hass):
    slots = asyncio.Semaphore(integration.MAX_SESSIONS)
    busy = most = 0

    async def work(client):
        nonlocal busy, most
        busy += 1
        most = max(most, busy)
        await asyncio.sleep(0.01)
        busy -= 1

    async def connect(*args, **kwargs):
        return await Motor().connect()

    blinds = [
        blind_module.Blind(hass, {"id": str(n), "name": str(n), "room": "", "address": ADDRESS,
                                  "key": KEY.hex()}, {}, slots)
        for n in range(12)
    ]
    with patch.object(blind_module, "establish_connection", connect):
        await asyncio.gather(*(blind._session(work) for blind in blinds))
    assert most == integration.MAX_SESSIONS


async def test_the_position_survives_a_restart(hass):
    from homeassistant.core import State

    entry = await set_up(hass, ADDRESS)
    cover = entity(hass, "cover", "blind")
    await hass.config_entries.async_unload(entry.entry_id)
    mock_restore_cache(hass, [State(cover, "open", {"current_tilt_position": 35})])
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(cover).attributes["current_tilt_position"] == 35


# Reading


async def test_readings(hass, motors):
    await set_up(hass)
    assert state(hass, "sensor", "battery").state == "unavailable"
    await call(hass, "button", "press", "read")
    assert state(hass, "sensor", "battery").state == "87"
    assert float(state(hass, "sensor", "interior_temperature").state) == 31.2
    assert state(hass, "sensor", "light").state == "875"
    assert state(hass, "sensor", "reported_position").state == "50"
    assert state(hass, "sensor", "signal").state == "-61"
    assert state(hass, "sensor", "heard_by").state == "Kitchen proxy"
    assert state(hass, "binary_sensor", "solar_charging").state == "on"
    assert state(hass, "binary_sensor", "usb_charging").state == "off"
    assert motors[ADDRESS].moves == []
    # A reading never changes what the cover shows: it may only repeat the last command.
    assert state(hass, "cover", "blind").state == "unknown"


async def test_reads_on_schedule_and_only_by_day(hass, motors):
    await set_up(hass)
    await pass_time(hass, minutes=2)
    assert [motors[a].sessions for a in (ADDRESS, OTHER)] == [1, 1]
    motors["sun"].return_value = False
    await pass_time(hass, minutes=31)
    assert motors[ADDRESS].sessions == 1
    motors["sun"].return_value = True
    await pass_time(hass, minutes=62)
    assert motors[ADDRESS].sessions == 2


async def test_never_reads_when_told_not_to(hass, motors):
    await set_up(hass, poll_minutes=0)
    await pass_time(hass, hours=3)
    assert motors[ADDRESS].sessions == 0


async def test_old_readings_go_away_after_three_failures(hass, motors, caplog):
    entry = await set_up(hass)
    blinds = entry.runtime_data
    await blinds.async_read_all()
    motors[ADDRESS].failures = 99
    for expected in ("87", "87", "unavailable"):
        await blinds.async_read_all()
        assert state(hass, "sensor", "battery").state == expected
    assert state(hass, "sensor", "last_read").state != "unavailable"
    assert state(hass, "cover", "blind").state != "unavailable"
    assert state(hass, "sensor", "battery", RIGHT).state == "87"
    motors[ADDRESS].failures = 0
    motors[ADDRESS].packet = sensor_packet(battery=60)
    await blinds.async_read_all()
    assert state(hass, "sensor", "battery").state == "60"
    assert not [r for r in caplog.records if r.levelname in ("WARNING", "ERROR")
                and "mysmartblinds" in r.name]


@pytest.mark.parametrize("packet", [None, b"\xff" * 14])
async def test_a_motor_without_a_usable_packet(hass, motors, packet):
    entry = await set_up(hass)
    motors[ADDRESS].packet = packet
    with pytest.raises(HomeAssistantError, match="sensor packet"):
        await call(hass, "button", "press", "read")
    # What did arrive is in the diagnostics.
    assert entry.runtime_data.blinds[0].raw["position"] == "64"
    assert not motors[ADDRESS].connected


# Scanning


async def scan(hass, entry):
    """Press the button and return the last scan, by characteristic."""
    await call(hass, "button", "press", "scan")
    last = (await async_get_config_entry_diagnostics(hass, entry))["blinds"][0]["scans"][-1]
    return last, {e["characteristic"][4:8]: e for e in last["entries"]}


async def test_a_scan_lists_everything_and_writes_only_the_key(hass, motors):
    entry = await set_up(hass)
    motor = motors[ADDRESS]
    result, found = await scan(hass, entry)
    assert result["complete"]
    assert len(result["entries"]) == 10
    assert motor.writes == [_uuid("1409")]
    assert motor.moves == []
    assert not motor.connected
    assert found["1404"]["value"] == "0102"
    assert found["1406"]["allows"] == ["write"]
    assert "value" not in found["1406"]
    assert found["1651"]["updates"] == [motor.packet.hex()]


async def test_a_scan_leaves_firmware_updates_alone(hass, motors):
    entry = await set_up(hass)
    _, found = await scan(hass, entry)
    assert found["1531"]["service"] == DFU
    assert found["1531"]["value"] == found["1534"]["value"] == "not touched"
    assert not [uuid for uuid in motors[ADDRESS].touched if uuid.startswith("0000153")]


async def test_a_scan_hides_key_name_and_address(hass, motors):
    entry = await set_up(hass)
    motors[ADDRESS].packet = b"\x01" + KEY[1:5] + b"\x02"
    result, found = await scan(hass, entry)
    assert found["1401"]["value"] == found["1409"]["value"] == found["1405"]["value"] == "hidden"
    assert found["1651"]["updates"] == ["hidden"]
    assert not {_uuid("1401"), _uuid("1409")} & set(motors[ADDRESS].touched)
    assert KEY[1:5].hex() not in json.dumps(result)


async def test_a_scan_goes_on_after_a_refusal(hass, motors):
    entry = await set_up(hass)
    motors[ADDRESS].refuses = {_uuid("1402")}
    result, found = await scan(hass, entry)
    assert result["complete"]
    assert found["1402"]["error"] == "BleakError"
    assert found["1404"]["value"] == "0102"


async def test_a_dropped_scan_keeps_what_it_has(hass, motors):
    entry = await set_up(hass)
    motors[ADDRESS].drops_at = _uuid("1404")
    with pytest.raises(HomeAssistantError, match="stopped early"):
        await scan(hass, entry)
    last = entry.runtime_data.blinds[0].scans[-1]
    assert not last["complete"]
    assert last["entries"][1]["value"] == "0000040019"
    assert len(last["entries"]) == 10


async def test_only_the_last_scans_are_kept(hass):
    entry = await set_up(hass)
    for _ in range(blind_module.MAX_SCANS + 2):
        await scan(hass, entry)
    assert len(entry.runtime_data.blinds[0].scans) == blind_module.MAX_SCANS


# The rest


async def test_the_device_goes_to_its_room(hass):
    entry = await set_up(hass, ADDRESS)
    device = device_registry.async_entries_for_config_entry(
        device_registry.async_get(hass), entry.entry_id
    )[0]
    assert area_registry.async_get(hass).async_get_area(device.area_id).name == "Office"


async def test_diagnostics_hold_no_key_address_or_name(hass, motors):
    entry = await set_up(hass)
    entry.runtime_data.blinds[0].last_error = f"Bluetooth error: lost {ADDRESS}"
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for secret in (KEY.hex(), ADDRESS, LEFT, "Left", "Office"):
        assert secret not in text
    assert "Kitchen proxy" in text


async def test_unload(hass, motors):
    entry = await set_up(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await pass_time(hass, hours=2)
    assert motors[ADDRESS].sessions == 0
