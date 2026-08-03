# About this project

## Why this fork exists

DoHome lights are commonly configured by IP address. That is practical for an initial connection, but it becomes fragile on networks where DHCP can assign a different address after a router restart, a lease renewal, or a device reconnect. A previously working Home Assistant integration can then lose local communication even though the same physical lamp is still on the network.

This project started to solve that specific problem without changing the local DoHome protocol or depending on a cloud service. It evolves the original [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb) integration by treating the lamp MAC address as its persistent network identity and the IP address as a replaceable connection detail.

## Design principles

- Keep control local and retain `dohome-api` compatibility.
- Preserve the original hardware-derived unique ID so an address change does not create a second entity.
- Store the normalized MAC in Home Assistant's Device Registry using the supported network-connection identifier.
- Use Home Assistant DHCP discovery for already registered devices to update a changed IP address.
- Reload only the affected config entry after an address change, creating a fresh TCP client without manual entity recreation.
- Avoid network scans, periodic `nmap`, direct shell commands, and ARP-cache assumptions that do not work on every Home Assistant installation.
- Ask the user for the MAC during the initial setup when the local device API cannot provide it safely.

## Relationship with the original project

This is intentionally not a replacement in place. It has its own domain, `dohome_rgb_mac`, allowing it to coexist with `dohome_rgb` while users validate their devices and move automations when necessary. It preserves the original MIT license and credits.

The project remains focused on the models supported by the original integration. The goal is a reliable local network identity for those devices, not broad compatibility claims for every product sold under the DoHome name.
