"""The integration in the newest Home Assistant, to find a break before users do.

    pip install homeassistant
    pip install -r <(python3 tests/ha/newest.py --requirements)
    python3 tests/ha/newest.py

The pytest suite next to this file needs a test kit made for one Home Assistant version, and
that kit lags behind. This starts the parts of Home Assistant the integration uses by hand, with
a stand-in motor. It also fails if Home Assistant logs that the integration uses something
deprecated. Ends with "failures: 0".
"""

import asyncio
import inspect
import json
import logging
import shutil
import sys
import tempfile
import warnings
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

DOMAIN = "mysmartblinds"
ROOT = Path(__file__).resolve().parents[2]

if "--requirements" in sys.argv:
    # What the Home Assistant integrations imported below need, at this version's pins.
    components = Path(find_spec("homeassistant").origin).parent / "components"
    needed = set()
    for name in ("bluetooth", "usb", "hassio", "http", "websocket_api", "frontend"):
        manifest = json.loads((components / name / "manifest.json").read_text())
        needed.update(manifest.get("requirements", []))
    print("\n".join(sorted(r for r in needed if not r.startswith("home-assistant-frontend"))))
    sys.exit()

sys.path.insert(0, str(Path(__file__).parent))

from homeassistant import config_entries, loader
from homeassistant.const import __version__
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import (
    area_registry,
    category_registry,
    device_registry,
    entity,
    entity_registry,
    floor_registry,
    frame,
    issue_registry,
    label_registry,
    restore_state,
    translation,
)
from motor import ADDRESS, OTHER, Motor, backup

# A warning about our own code is a failure. Home Assistant's own are not ours to fix.
warnings.filterwarnings("error", module=r"custom_components\.mysmartblinds")

failures = 0


def check(name, ok, detail=""):
    global failures
    failures += not ok
    print(("ok    " if ok else "FAIL  ") + name + (f"  {detail}" if detail and not ok else ""))


class Reports(logging.Handler):
    """Collects errors, and Home Assistant's complaints about how it is used."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.found = []

    def emit(self, record):
        text = record.getMessage()
        if record.levelno >= logging.ERROR or "Detected" in text or "deprecated" in text:
            self.found.append(text)


async def start_home_assistant(config):
    hass = HomeAssistant(config)
    frame.async_setup(hass)
    loader.async_setup(hass)
    entity.async_setup(hass)
    translation.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    for registry in (area_registry, category_registry, device_registry, entity_registry,
                     floor_registry, issue_registry, label_registry):
        if hasattr(registry, "async_setup"):
            registry.async_setup(hass)
        loading = registry.async_load(hass)
        if inspect.isawaitable(loading):
            await loading
    loading = restore_state.async_load(hass)
    if inspect.isawaitable(loading):
        await loading
    hass.set_state(CoreState.running)
    return hass


async def scenario(hass, folder):
    from custom_components.mysmartblinds import blind, config_flow, scan

    for name in ("async_ble_device_from_address", "async_last_service_info",
                 "async_scanner_by_source", "async_scanner_devices_by_address"):
        check(f"bluetooth still offers {name}", hasattr(blind.bluetooth, name))

    motors = {ADDRESS: Motor(), OTHER: Motor()}

    async def connect(client_class, device, name, **kwargs):
        inspect.signature(real_connect).bind(client_class, device, name, **kwargs)
        return await motors[device.address].connect()

    @contextmanager
    def uploaded(hass, file_id):
        path = folder / "backup.json"
        path.write_text(backup(*motors))
        yield path

    real_connect = blind.establish_connection
    flows = hass.config_entries.flow
    with (
        patch.object(config_flow, "process_uploaded_file", uploaded),
        patch.object(blind, "establish_connection", connect),
        patch.object(blind, "SETTLE", 0),
        patch.object(scan, "LISTEN", 0),
        patch.object(blind.bluetooth, "async_ble_device_from_address",
                     lambda hass, address, connectable: SimpleNamespace(address=address)),
        patch.object(blind.bluetooth, "async_last_service_info",
                     lambda hass, address, connectable: SimpleNamespace(rssi=-61, source="proxy")),
        patch.object(blind.bluetooth, "async_scanner_by_source",
                     lambda hass, source: SimpleNamespace(name="Kitchen proxy")),
    ):
        form = await flows.async_init(DOMAIN, context={"source": "user"})
        form = await flows.async_configure(form["flow_id"], {"backup": str(uuid4())})
        check("the backup is read", form.get("step_id") == "blinds", str(form.get("errors")))
        result = await flows.async_configure(form["flow_id"], {})
        check("setup works", result["type"] == "create_entry", str(result))
        entry = result["result"]
        await hass.async_block_till_done()
        covers = hass.states.async_all("cover")
        check("two covers", len(covers) == 2, str(entry.state))
        if len(covers) != 2:
            return

        async def call(platform, service, entity_id, **data):
            await hass.services.async_call(
                platform, service, {"entity_id": entity_id, **data}, blocking=True
            )

        left = "cover.office_left"
        if hass.states.get(left) is None:
            left = min(cover.entity_id for cover in covers)
        await call("cover", "close_cover_tilt", left)
        check("it closes", hass.states.get(left).state == "closed")
        await call("cover", "set_cover_tilt_position", left, tilt_position=30)
        check("it moves", motors[ADDRESS].moves == [200, 60], str(motors[ADDRESS].moves))
        name = left.removeprefix("cover.")
        await call("button", "press", f"button.{name}_read_now")
        check("it reads", hass.states.get(f"sensor.{name}_battery").state == "87")
        await call("button", "press", f"button.{name}_scan")
        check("it scans", len(entry.runtime_data.blinds[0].scans) == 1)
        await call("number", "set_value", f"number.{name}_open_position", value=40)
        await call("cover", "open_cover_tilt", left)
        check("settings apply", motors[ADDRESS].moves[-1] == 80)

        form = await hass.config_entries.options.async_init(entry.entry_id)
        await hass.config_entries.options.async_configure(
            form["flow_id"], {"enabled": ["c60504030201"], "poll_minutes": "60"}
        )
        await hass.async_block_till_done()
        devices = device_registry.async_entries_for_config_entry(
            device_registry.async_get(hass), entry.entry_id
        )
        check("options remove a blind", len(devices) == 1, str(len(devices)))
        check("unload works", await hass.config_entries.async_unload(entry.entry_id))


async def main():
    reports = Reports()
    logging.getLogger().addHandler(reports)

    async def no_dependencies(*args, **kwargs):
        return []

    with tempfile.TemporaryDirectory() as config:
        shutil.copytree(ROOT / "custom_components", Path(config) / "custom_components")
        sys.path.insert(0, config)
        hass = await start_home_assistant(config)
        with patch("homeassistant.setup._async_process_dependencies", no_dependencies):
            await scenario(hass, Path(config))
        await hass.async_stop(force=True)
    check("Home Assistant has no complaints", not reports.found, "\n".join(reports.found))


print(f"Home Assistant {__version__}")
asyncio.run(main())
print(f"failures: {failures}")
sys.exit(1 if failures else 0)
