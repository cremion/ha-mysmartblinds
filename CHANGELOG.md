# Changelog

Each version's section becomes its release notes. A pull request that raises `version` in
`manifest.json` adds its section here.

## 0.1.1: scan a motor

- **New Scan button for each blind.** It lists everything the motor offers over Bluetooth, to find out what else can be supported. It doesn't move the blind or change anything on it. The result is in the diagnostics, without the key, address or name.
- The first real motor has answered through an ESPHome Bluetooth proxy.
- The install steps are for the Marketplace, which replaced HACS in Home Assistant 2026.11.

## 0.1.0: first version, for testing

**Not yet tried on a real motor.** Add one blind first and see how it behaves.

- **Setup from the app's backup:** upload the file exported from the MySmartBlinds app and choose which blinds to add.
- **Tilt control:** open, close or set any tilt. Each blind has its own open position and closing direction. Failed moves are tried again, and a newer command replaces an older one.
- **Readings:** battery, charging, temperatures, light, signal, and which Bluetooth proxy hears the blind best. Read every 30 minutes while the sun is up, or on demand.
