"""Configuration and DHCP flow for DoHome RGB Using MAC Address."""

from __future__ import annotations

import asyncio
import logging
from ipaddress import IPv4Network, ip_network
from typing import override

import voluptuous as vol
from dohome.exc.base import DoHomeException
from dohome.types.device import encode_device_id
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .const import CONF_HOST, CONF_INFO, CONF_MAC, CONF_SUBNET, DOMAIN
from .coordinator import DoHomeCoordinator, ProtocolProbeTelemetry
from .discovery import DiscoveryReport, DoHomeDiscoveryEngine
from .discovery import mac_from_device_info as _mac_from_device_info
from .discovery import mask_mac as _mask_mac
from .discovery import normalize_mac as _normalize_mac

_LOGGER = logging.getLogger(__name__)
CONF_DEEP_DISCOVER = "deep_discover"


def _entry_title(host: str) -> str:
    """Return the consistent user-facing title for a discovered device."""
    return f"DoHome {host}"


class DoHomeRGBMacConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle configuration and registered-device DHCP updates."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None
        self._info: dict[str, object] | None = None
        self._discovered: dict[str, tuple[str, dict[str, object], str]] = {}
        self._discovery_report = DiscoveryReport()
        self._discovery_subnet: IPv4Network | None = None

    @staticmethod
    async def _async_probe(
        host: str, telemetry: ProtocolProbeTelemetry | None = None
    ) -> dict[str, object]:
        coordinator = DoHomeCoordinator(host, None, probe_telemetry=telemetry)
        return await coordinator.async_get_device_info()

    async def _async_discover_by_mac(
        self, mac: str
    ) -> tuple[str, dict[str, object]] | None:
        """Locate an online lamp using cached and protocol discovery sources."""
        result = await DoHomeDiscoveryEngine(
            self.hass, self._async_probe
        ).async_discover(
            deep=True,
            target_mac=mac,
            extra_subnet=self._discovery_subnet,
        )
        self._discovery_report = result.report
        if not result.devices:
            return None
        device = next(iter(result.devices.values()))
        return device.host, device.info

    async def _async_discover_lights(self, *, deep: bool) -> int:
        """Discover and validate compatible DoHome light devices on the LAN."""
        result = await DoHomeDiscoveryEngine(
            self.hass, self._async_probe
        ).async_discover(deep=deep, extra_subnet=self._discovery_subnet)
        self._discovery_report = result.report
        self._discovered.clear()
        configured_entries = self.hass.config_entries.async_entries(DOMAIN)
        for device_id, device in result.devices.items():
            if any(
                entry.unique_id == device_id
                or _normalize_mac(entry.data.get(CONF_MAC)) == device.mac
                for entry in configured_entries
            ):
                self._discovery_report.already_configured += 1
                _LOGGER.debug(
                    "Skipping already configured DoHome light at %s with MAC %s",
                    device.host,
                    _mask_mac(device.mac),
                )
                continue
            self._discovered[device_id] = (device.host, device.info, device.mac)
        if not self._discovered:
            if result.devices:
                _LOGGER.debug(
                    "All %d compatible DoHome light(s) found by discovery are "
                    "already configured",
                    len(result.devices),
                )
                return 0
            _LOGGER.warning(
                "No compatible DoHome lights were found; DHCP=%d trackers=%d "
                "UDP=%d candidates=%d TCP-open=%d scanned=%d networks=%s "
                "broadcasts=%s protocol-failures=%s",
                result.report.dhcp_records,
                result.report.tracker_candidates,
                result.report.udp_responses,
                result.report.candidate_hosts,
                result.report.tcp_open_hosts,
                result.report.scanned_hosts,
                result.report.scanned_networks or result.report.enabled_networks,
                result.report.broadcast_targets_detail,
                result.report.failure_counts,
            )
        return len(self._discovered)

    @staticmethod
    def _parse_subnet(value: object) -> IPv4Network | None:
        """Validate an optional, private IPv4 CIDR provided for discovery."""
        if value is None or value == "":
            return None
        if not isinstance(value, str):
            raise ValueError("subnet must be text")
        subnet = ip_network(value.strip(), strict=False)
        if not isinstance(subnet, IPv4Network) or not subnet.is_private:
            raise ValueError("subnet must be a private IPv4 network")
        return subnet

    @staticmethod
    def _user_schema() -> vol.Schema:
        """Return the manual and discovery configuration form schema."""
        return vol.Schema(
            {
                vol.Optional(CONF_HOST): str,
                vol.Optional(CONF_MAC): str,
                vol.Optional(
                    CONF_SUBNET,
                    description={"suggested_value": "192.168.1.0/24"},
                ): str,
                vol.Optional(CONF_DEEP_DISCOVER, default=False): bool,
            }
        )

    @override
    async def async_step_user(self, user_input: dict[str, str | bool] | None = None):
        """Request a reachable IP address or hostname."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._discovery_subnet = self._parse_subnet(user_input.get(CONF_SUBNET))
            except ValueError:
                errors["base"] = "invalid_subnet"
                return self.async_show_form(
                    step_id="user",
                    data_schema=self._user_schema(),
                    errors=errors,
                    description_placeholders=self._discovery_report.placeholders(),
                )
            discovery_requested = bool(user_input.get(CONF_DEEP_DISCOVER))
            if discovery_requested and not errors:
                if await self._async_discover_lights(
                    deep=True
                ):
                    return await self.async_step_discovery()
                errors["base"] = (
                    "all_devices_configured"
                    if self._discovery_report.already_configured
                    else "no_devices_found"
                )
            host_value = user_input.get(CONF_HOST, "")
            host = host_value.strip() if isinstance(host_value, str) else ""
            mac_value = user_input.get(CONF_MAC)
            provided_mac = _normalize_mac(
                mac_value if isinstance(mac_value, str) else None
            )
            if discovery_requested:
                pass
            elif not host and not user_input.get(CONF_MAC):
                errors["base"] = "missing_connection_details"
            elif user_input.get(CONF_MAC) and provided_mac is None:
                errors["base"] = "invalid_mac"
            elif not host and provided_mac is not None:
                discovered = await self._async_discover_by_mac(provided_mac)
                if discovered is None:
                    await self.async_set_unique_id(f"mac_{provided_mac}")
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=provided_mac,
                        data={CONF_MAC: provided_mac},
                    )
                self._host, self._info = discovered
                await self._async_set_device_unique_id(provided_mac)
                return self._async_create_config_entry(provided_mac)
            elif host:
                try:
                    info = await self._async_probe(host)
                except TimeoutError:
                    errors["base"] = "timeout"
                except (DoHomeException, OSError, asyncio.IncompleteReadError):
                    errors["base"] = "cannot_connect"
                else:
                    self._host = host
                    self._info = info
                    mac = provided_mac or _mac_from_device_info(info)
                    if mac:
                        await self._async_set_device_unique_id(mac)
                        return self._async_create_config_entry(mac)
                    return await self.async_step_mac()
        return self.async_show_form(
            step_id="user",
            data_schema=self._user_schema(),
            errors=errors,
            description_placeholders=self._discovery_report.placeholders(),
        )

    async def async_step_discovery(self, user_input: dict[str, str] | None = None):
        """Let the user select a validated DoHome light found by UDP."""
        if user_input is not None:
            selected = self._discovered.get(user_input["device"])
            if selected is None:
                return self.async_abort(reason="discovery_expired")
            self._host, self._info, mac = selected
            await self.async_set_unique_id(user_input["device"])
            self._abort_if_unique_id_configured()
            return self._async_create_config_entry(mac)

        choices = {
            # This is an explicit, local user selection screen. Showing the full
            # MAC lets users distinguish identical lamps without exposing it in
            # regular logs or diagnostics.
            device_id: f"{info['hardware']['type']} ({mac})"
            for device_id, (_, info, mac) in self._discovered.items()
        }
        return self.async_show_form(
            step_id="discovery",
            data_schema=vol.Schema({vol.Required("device"): vol.In(choices)}),
            description_placeholders=self._discovery_report.placeholders(),
        )

    async def async_step_mac(self, user_input: dict[str, str] | None = None):
        """Request a manual MAC address when HA cannot determine it."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mac = _normalize_mac(user_input[CONF_MAC])
            if mac is None:
                errors["base"] = "invalid_mac"
            else:
                await self._async_set_device_unique_id(mac)
                return self._async_create_config_entry(mac)
        return self.async_show_form(
            step_id="mac",
            data_schema=vol.Schema({vol.Required(CONF_MAC): str}),
            errors=errors,
            description_placeholders={"host": self._host or ""},
        )

    async def _async_set_device_unique_id(self, mac: str) -> None:
        """Set the original hardware identity, filling a missing API MAC safely."""
        if self._info is None:
            raise RuntimeError("Cannot identify a device before a successful probe")
        hardware = self._info.get("hardware")
        if not isinstance(hardware, dict):
            raise RuntimeError("DoHome device information has no hardware identity")
        identity_hardware = {**hardware, "mac": mac}
        unique_id = encode_device_id(identity_hardware)
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()

    def _async_create_config_entry(self, mac: str):
        if self._host is None or self._info is None:
            raise RuntimeError("MAC step was entered without a successful probe")
        normalized_mac = _normalize_mac(mac)
        if normalized_mac is None:
            raise RuntimeError("Config entry creation received an invalid MAC")
        if any(
            _normalize_mac(entry.data.get(CONF_MAC)) == normalized_mac
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        ):
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(
            title=_entry_title(self._host),
            data={
                CONF_HOST: self._host,
                CONF_MAC: normalized_mac,
                CONF_INFO: self._info,
                **(
                    {CONF_SUBNET: str(self._discovery_subnet)}
                    if self._discovery_subnet is not None
                    else {}
                ),
            },
        )

    @override
    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo):
        """Update an already configured device when DHCP assigns another IP."""
        mac = _normalize_mac(discovery_info.macaddress)
        if mac is None:
            return self.async_abort(reason="invalid_dhcp_mac")
        entry = next(
            (
                config_entry
                for config_entry in self.hass.config_entries.async_entries(DOMAIN)
                if _normalize_mac(config_entry.data.get(CONF_MAC)) == mac
            ),
            None,
        )
        if entry is None:
            return self.async_abort(reason="unknown_dhcp_device")
        new_host = discovery_info.ip
        if entry.data.get(CONF_HOST) == new_host and CONF_INFO in entry.data:
            return self.async_abort(reason="already_configured")
        old_host = entry.data.get(CONF_HOST, "awaiting DHCP")
        new_data = {**entry.data, CONF_HOST: new_host, CONF_MAC: mac}
        try:
            info = await self._async_probe(new_host)
        except (TimeoutError, DoHomeException, OSError, asyncio.IncompleteReadError):
            info = None
        if info is not None:
            new_data[CONF_INFO] = info
        self.hass.config_entries.async_update_entry(
            entry,
            data=new_data,
            title=_entry_title(new_host),
            unique_id=(encode_device_id(info["hardware"]) if info else entry.unique_id),
        )
        _LOGGER.info(
            "Updated device address after DHCP discovery: %s -> %s",
            old_host,
            new_host,
        )
        await self.hass.config_entries.async_reload(entry.entry_id)
        return self.async_abort(reason="address_updated")

    @staticmethod
    @override
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return options flow handler."""
        return DoHomeRGBMacOptionsFlow()


class DoHomeRGBMacOptionsFlow(OptionsFlow):
    """Allow the last known address and MAC to be corrected."""

    async def async_step_init(self, user_input: dict[str, str] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input.get(CONF_HOST, "").strip()
            mac = _normalize_mac(user_input.get(CONF_MAC))
            try:
                subnet = DoHomeRGBMacConfigFlow._parse_subnet(
                    user_input.get(CONF_SUBNET)
                )
            except ValueError:
                subnet = None
                errors["base"] = "invalid_subnet"
            if mac is None:
                errors["base"] = "invalid_mac"
            elif errors:
                pass
            elif not host:
                errors["base"] = "missing_host"
            else:
                try:
                    info = await DoHomeRGBMacConfigFlow._async_probe(host)
                except TimeoutError:
                    errors["base"] = "timeout"
                except (DoHomeException, OSError, asyncio.IncompleteReadError):
                    errors["base"] = "cannot_connect"
                else:
                    new_data = {
                        **self.config_entry.data,
                        CONF_HOST: host,
                        CONF_MAC: mac,
                        CONF_INFO: info,
                    }
                    if subnet is None:
                        new_data.pop(CONF_SUBNET, None)
                    else:
                        new_data[CONF_SUBNET] = str(subnet)
                    self.hass.config_entries.async_update_entry(
                        self.config_entry,
                        data=new_data,
                        title=_entry_title(host),
                        unique_id=encode_device_id(info["hardware"]),
                    )
                    await self.hass.config_entries.async_reload(
                        self.config_entry.entry_id
                    )
                    return self.async_create_entry(title="", data={})
        current_host = self.config_entry.data.get(CONF_HOST, "")
        current_mac = self.config_entry.data.get(CONF_MAC, "")
        current_subnet = self.config_entry.data.get(CONF_SUBNET, "")
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=current_host): str,
                    vol.Required(CONF_MAC, default=current_mac): str,
                    vol.Optional(CONF_SUBNET, default=current_subnet): str,
                }
            ),
            errors=errors,
        )
