# Changelog

## 0.2.1

- Fix Home Assistant manifest key ordering required by Hassfest.
- Prepare the release metadata for HACS validation.

## 0.2.0

- Add quick discovery using Home Assistant's official DHCP cache and existing device trackers.
- Send native DoHome broadcasts to every enabled IPv4 network interface.
- Add explicit, bounded deep discovery for TCP port 5555 on supported local subnets.
- Require a valid DoHome handshake, MAC, Hardware ID, and compatible light type before enrollment.
- Show non-sensitive discovery counters directly in the configuration flow.
- Add detailed masked logging and automated tests for DHCP-cache and TCP-only discovery.

## 0.1.0

- Initial fork of `mishamyrt/dohome_rgb` with separate `dohome_rgb_mac` domain.
- Store normalized MAC addresses and register them in the Home Assistant Device Registry.
- Update the saved IP address from Home Assistant DHCP discovery.
- Add manual setup with MAC-address fallback, diagnostics, English and Brazilian Portuguese translations.
- Prepare the repository for HACS and Home Assistant validation.
