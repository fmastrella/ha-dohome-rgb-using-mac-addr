# DoHome RGB Using MAC Address

Custom Home Assistant integration for compatible local DoHome RGB lights and strips. This repository is a fork of [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb), retaining its MIT license and original credits.

Languages: [English](README.md) · [Português do Brasil](README.pt-BR.md) · [Español](README.es.md)

Read [about this project](ABOUT.md) for the motivation behind the fork.

Its main difference is persistent network identity: it stores the lamp MAC address and accepts Home Assistant DHCP discovery updates to replace the last known IP address automatically. The original `dohome_rgb` and this `dohome_rgb_mac` integration use different domains, so they can be installed together while you test.

## Features

- Local control using `dohome-api` (no cloud or telemetry).
- RGB, white-temperature, brightness, on/off, polling and reconnect attempts.
- Hardware-derived entity `unique_id`, independent from IP address.
- Normalized MAC stored in the config entry and Device Registry.
- DHCP-driven IP update followed by a safe config-entry reload.
- English and Brazilian Portuguese UI, options, and diagnostics.

## Requirements and compatibility

- Home Assistant 2026.7 or later.
- A DoHome device already connected to Wi-Fi, normally using the DoHome app.
- A model compatible with the original integration. Compatibility with every DoHome device is not promised.

After the initial Wi-Fi setup, control is local through Home Assistant.

## Installation

### HACS

In HACS, add this as a custom integration repository:

```
https://github.com/fmastrella/ha-dohome-rgb-using-mac-addr
```

Download it, restart Home Assistant, then add **DoHome RGB Using MAC Address** from Settings → Devices & services.

### Manual

Copy `custom_components/dohome_rgb_mac` to `/config/custom_components/dohome_rgb_mac`, then restart Home Assistant.

## Configuration and MAC discovery

1. Enter the lamp's current IP address or hostname, enter only its MAC address, or select **Discover DoHome lights on the local network**.
2. Optional network discovery sends one local DoHome UDP broadcast, then verifies each responder over TCP and lists only compatible DoHome light types. It never performs a network-wide IP scan.
3. With MAC only, the integration uses the same native UDP discovery and verifies that the returned hardware MAC matches before enrollment.
4. If no lamp responds to MAC-only setup, it creates a MAC-only entry and waits for the next Home Assistant DHCP discovery for that MAC.
5. Find the MAC in your router, the Home Assistant DHCP browser, or the device details. Common forms (`AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff`, `aabbccddeeff`) are normalized by Home Assistant.

The MAC is not exposed as a separate entity. It is registered as the device's network connection in the Device Registry.

## Dynamic IP behavior

The manifest opts into Home Assistant's `registered_devices` DHCP discovery. When DHCP announces the registered MAC at a new IP address, the integration updates `CONF_HOST` through the official config-entry API and reloads only that entry. The hardware-based entity unique ID and device identifier remain unchanged, so Home Assistant retains the entity registry record, names, history, areas, and automations.

The reload strategy is intentionally used for the first release: it recreates the DoHome TCP client at the new address without maintaining an old connection. A guard prevents reload when the address is unchanged.

## Moving from the original integration

No entries are migrated automatically because this integration intentionally has a separate domain.

1. Install this integration alongside `dohome_rgb`.
2. Add the same lamp using its current address and MAC.
3. Verify local control and a DHCP address change.
4. Move automations if the new entity ID differs in your installation.
5. Remove the original integration only after testing.

## Diagnostics and troubleshooting

Download diagnostics from the integration page when reporting an issue. It includes the entry ID, current host, partial MAC, connection state, nonsensitive device metadata, and integration version. It masks the full MAC and includes no credentials or tokens.

- **Device not found / connection refused:** confirm it is powered, on the same reachable network, and its initial address is current.
- **Timeout:** verify Wi-Fi and retry; an offline lamp remains as an unavailable entity and is retried by polling.
- **MAC not found:** enter the MAC manually from the router or DHCP browser.
- **New IP not applied:** ensure Home Assistant's DHCP integration is loaded and that it sees the device's DHCP lease. Static IP changes are not DHCP events; update the host in integration options.

## Development

Install test dependencies and run:

```sh
pytest
ruff check .
```

The tests mock DoHome communication; no physical lamp is required.

## Credits and license

Forked from [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb), originally developed by Mikhael Khrustik. The original component also credits Rave and the [SmartArduino DoHome component](https://github.com/SmartArduino/DoHome/tree/master/DoHome_HassAssistant_Component). Licensed under the [MIT License](LICENSE).
