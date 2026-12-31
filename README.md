# ha-mysmartblinds

A Home Assistant integration for first-generation MySmartBlinds tilt motors. It controls them over
Bluetooth, through Home Assistant's own adapters or ESPHome Bluetooth proxies, with no cloud and no
hub.

This is not an official MySmartBlinds project.

> **Status: for testing.** The first version was built from other people's findings and tested with
> stand-in motors only. Add one blind first.

## Will it work with my blinds?

It is for the motors that tilt the slats of existing horizontal blinds and that show up over
Bluetooth as `SmartBlind_DFU`. It is not for the later Tilt roller shades, which show up as
`RollerSh`. For those, see [ha-smartblinds-ble](https://github.com/benbalter/ha-smartblinds-ble).

You need:

- Home Assistant 2026.10.4 or newer
- A Bluetooth adapter in Home Assistant, or an ESPHome Bluetooth proxy with `active: true`, near the blinds
- A backup exported from the MySmartBlinds Android app. It holds each motor's key, and without the
  key a motor ignores everything. Backups from an iPhone have not been tried
- [HACS](https://hacs.xyz)

**If you still have the old cloud integration** ([docBliny/ha-mysmartblinds](https://github.com/docBliny/ha-mysmartblinds)), remove it first. Both use the
name `mysmartblinds` inside Home Assistant, so only one can be installed.

**Keep the backup private.** Anyone with it, and in Bluetooth range, can move your blinds. Never
attach it to an issue.

## Install

1. In Home Assistant, open **HACS**.
2. Open the three-dot menu at the top right and choose **Custom repositories**.
3. Paste `https://github.com/cremion/ha-mysmartblinds`, choose the type **Integration**, and add it.
4. Search HACS for **ha-mysmartblinds**, open it and download it.
5. Restart Home Assistant.

## Set up

1. Go to **Settings > Devices & services > Add integration** and choose **ha-mysmartblinds**.
2. Upload the backup file.
3. Choose the blinds to add. Start with one.

Close the MySmartBlinds app on every phone first. A motor accepts one connection at a time, so an open
app keeps Home Assistant out.

**To add or remove blinds later**, or to change how often they are read, click the gear of the entry.
**If you replaced or renamed a blind in the app**, export a new backup and choose **Reconfigure** in
the entry's three-dot menu.

## Tilt positions

| Tilt | Slats |
|---|---|
| 0% | Closed one way |
| 50% | Flat |
| 100% | Closed the other way |

Which end is slats up may depend on how the motor is mounted. Try both, then set **Close to** on the
blind's device page.

## What you get for each blind

| Entity | Shows or does |
|---|---|
| The blind | Open, close, or set the tilt |
| Open position | The tilt it goes to when it opens. 50% to start with |
| Close to | Which end it goes to when it closes. 100% to start with |
| Battery, Solar charging, USB charging | As the motor reports them |
| Interior temperature, Battery temperature | The conversion to degrees is unconfirmed, and so is where the sensors sit. Compare with a thermometer before relying on them |
| Light (raw) | Goes up with more light. Not in lux |
| Reported position | What the motor says its position is. It may be the last command repeated, not a measurement |
| Signal, Heard by | How well the best adapter or proxy hears the blind, and which one that is |
| Last read | When the motor last answered |
| Read now | Reads the motor right away, without moving it |

Three more raw values (battery voltage, battery charge, solar voltage) are switched off to start with.

The position on the blind itself is **where it was last sent**. If you move it another way, Home
Assistant doesn't know.

## Good to know

- **Every connection is short:** connect, send the key, act, disconnect. At most 3 blinds are contacted
  at the same time, so a group moves in a ripple.
- **A move is tried up to 4 times.** If all fail, the action reports an error and the position stays as
  it was. A newer command replaces an older one that is still waiting.
- **Reading costs some battery.** It happens every 30 minutes and only while the sun is up. After three
  failed readings in a row, the readings become unavailable. You can still move the blind.
- **Old schedules may still be running.** Motors are reported to keep the schedules they were given in the
  app. If a blind moves by itself, remove its schedules there.
- **The keys are stored in Home Assistant**, unencrypted, like those of other integrations. They are also in
  its backups.

## If something is wrong

"No Bluetooth adapter or proxy in range hears the blind" means it is out of range, its battery is
empty, or a phone or hub is connected to it. Check **Signal** and **Heard by**, and move a proxy closer.

For anything else, download the diagnostics from the entry's three-dot menu and open an
[issue](https://github.com/cremion/ha-mysmartblinds/issues). The diagnostics hold no keys, addresses or
blind names. They do name your Bluetooth adapters and proxies.

## Tests

    python3 -I -W error tests/test_protocol.py

It needs only Python, not Home Assistant.

The tests in `tests/ha` run the integration inside a real Home Assistant, with stand-in motors (Python
3.14):

    pip install -r tests/ha/requirements.txt
    python3 -m pytest tests/ha

Every Monday, `tests/ha/newest.py` tries it in the newest Home Assistant.

## Releases

A pull request that raises `version` in `manifest.json` also adds that version's section to
[CHANGELOG.md](CHANGELOG.md). Once it is merged and the checks pass on `main`, the release publishes
itself. A pull request that leaves the version alone releases nothing.

## Credits

The motors' language was worked out by others. No code was copied from them.

- [dnschneid/pysmartblinds](https://github.com/dnschneid/pysmartblinds): the original reverse engineering
- [tylerdurden94/MySmartBlinds](https://github.com/tylerdurden94/MySmartBlinds): the backup file, the readings
  and charging
- [PopPop's post](https://community.home-assistant.io/t/local-control-of-first-gen-mysmartblinds-tilt-motors-with-esphome-no-cloud/1026182)
  in the Home Assistant community: control from ESPHome
- [benbalter/smartblinds-ble](https://github.com/benbalter/smartblinds-ble): protocol notes, and a warning about
  connections that a proxy never gets back

## License

[MIT](LICENSE)
