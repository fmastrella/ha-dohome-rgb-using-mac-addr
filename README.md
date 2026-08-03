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

1. Enter the current IP address or hostname, enter only a MAC, or select automatic discovery.
2. **Quick discovery** checks Home Assistant's official DHCP cache and `device_tracker` states and broadcasts native DoHome discovery on every enabled IPv4 interface.
3. **Deep discovery** adds an on-demand TCP search for DoHome port `5555`. It uses bounded concurrency and timeouts, invokes no shell or Nmap, and automatically skips networks larger than 1024 hosts.
4. Every candidate must complete the DoHome handshake, provide a valid MAC and Hardware ID, and declare a compatible light type before it is offered for confirmation.
5. With MAC only, the integration checks the quick sources and verifies that the returned hardware MAC matches.
6. If no lamp responds to MAC-only setup, it creates a MAC-only entry and waits for the next Home Assistant DHCP discovery for that MAC.
7. Common forms (`AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff`, `aabbccddeeff`) are normalized by Home Assistant.
8. **Optional IPv4 subnet:** if Home Assistant runs in a VM or container with a different detected network, enter the lamps' private subnet in CIDR notation (for example, `192.168.1.0/24`). It is added to native DoHome broadcasts and to deep TCP discovery. This helps diagnose virtual-network visibility, but it cannot bypass routing or VirtualBox NAT isolation.

After each attempt, the form reports DHCP records, trackers, broadcasts, UDP responses, TCP candidates, rejections, and validated lights.

### Using the discovery fields

- **IP address or hostname:** leave this blank when you want the integration to find a lamp. Use it only when you already know the lamp's current address.
- **MAC address:** optional, but recommended when you know it. Enter `AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff`, or `aabbccddeeff`; all formats are accepted.
- **Optional IPv4 subnet:** normally leave this blank. If Home Assistant runs in a VirtualBox NAT network or does not show the lamps' LAN in the discovery report, enter the lamps' network in CIDR notation, such as `192.168.1.0/24`. Do not enter a single host address without `/24` (or the correct prefix).
- **Quick automatic discovery:** start here. It reads local DHCP/tracker information and sends DoHome UDP broadcasts.
- **Deep TCP discovery:** enable this with the optional subnet when quick discovery finds nothing. It tries TCP port `5555` on the subnet's usable addresses, with limits and timeouts. A `/24` scans up to 254 hosts.

The subnet field is a discovery aid only. It does not change Home Assistant, VirtualBox, your router, or the lamp network configuration.

### Protocol-probe diagnostics

For every TCP candidate, discovery uses the same `dohome-api` `APIClient.get_device_info()` handshake as the original integration: it opens TCP port `5555`, sends `{"cmd":4}\r\n`, reads the response, checks the command/result codes, and parses the device ID and supported light type. The probe uses a 2.5-second connect timeout, a 4.5-second read timeout, and an 8-second total limit.

With DEBUG logging enabled, the integration records each candidate IP, TCP timing, write status, bounded raw response (up to 256 bytes), parser fields, and an explicit rejection reason. The report separately counts read timeouts, invalid packets, unsupported responses, missing fields, parse errors, unexpected disconnects, library exceptions, and unknown errors.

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
- **Network discovery found no lights:** try deep discovery. Quick discovery uses the DHCP cache and directed broadcasts for all network interfaces selected in Home Assistant; deep discovery also checks TCP port `5555` across supported subnets. For more detail, temporarily enable:

  ```yaml
  logger:
    logs:
      custom_components.dohome_rgb_mac: debug
      dohome: debug
  ```

  Restart Home Assistant, run discovery again, and open **Settings → System → Logs**. The messages record candidate sources, broadcasts, open ports, TCP validation, and discard reasons; MAC addresses are masked.

## Development

Install test dependencies and run:

```sh
pytest
ruff check .
```

The tests mock DoHome communication; no physical lamp is required.

## Credits and license

Forked from [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb), originally developed by Mikhael Khrustik. The original component also credits Rave and the [SmartArduino DoHome component](https://github.com/SmartArduino/DoHome/tree/master/DoHome_HassAssistant_Component). Licensed under the [MIT License](LICENSE).
