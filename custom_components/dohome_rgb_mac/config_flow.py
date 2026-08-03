"""Configuration and DHCP flow for DoHome RGB Using MAC Address."""

from __future__ import annotations

import asyncio
import logging
from typing import override

import voluptuous as vol
from dohome.exc.base import DoHomeException
from dohome.types.device import encode_device_id
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .const import CONF_HOST, CONF_INFO, CONF_MAC, DOMAIN
from .coordinator import DoHomeCoordinator

_LOGGER = logging.getLogger(__name__)


def _normalize_mac(value: str | None) -> str | None:
    """Normalize a MAC using Home Assistant's canonical helper."""
    if not value:
        return None
    try:
        return format_mac(value)
    except ValueError:
        return None


def _mac_from_device_info(info: dict[str, object]) -> str | None:
    """Extract a MAC if the local DoHome API reports one.

    This is the only safe automatic source during a manual flow: Home
    Assistant intentionally has no public IP-to-MAC/ARP lookup API. DHCP will
    take over address tracking after enrollment; otherwise the user provides
    the MAC in the fallback form.
    """
    for key in ("mac", "mac_address", "macaddress"):
        value = info.get(key)
        if isinstance(value, str) and (mac := _normalize_mac(value)):
            return mac
    hardware = info.get("hardware")
    if not isinstance(hardware, dict):
        return None
    for key in ("mac", "mac_address", "macaddress"):
        value = hardware.get(key)
        if isinstance(value, str) and (mac := _normalize_mac(value)):
            return mac
    return None


class DoHomeRGBMacConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle configuration and registered-device DHCP updates."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None
        self._info: dict[str, object] | None = None

    async def _async_probe(self, host: str) -> dict[str, object]:
        coordinator = DoHomeCoordinator(host, None)
        return await coordinator.async_get_device_info()

    @override
    async def async_step_user(self, user_input: dict[str, str] | None = None):
        """Request a reachable IP address or hostname."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                info = await self._async_probe(host)
            except TimeoutError:
                errors["base"] = "timeout"
            except (DoHomeException, OSError, asyncio.IncompleteReadError):
                errors["base"] = "cannot_connect"
            else:
                unique_id = encode_device_id(info["hardware"])
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                self._host = host
                self._info = info
                mac = _mac_from_device_info(info)
                if mac:
                    return self._async_create_config_entry(mac)
                return await self.async_step_mac()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_HOST): str}),
            errors=errors,
        )

    async def async_step_mac(self, user_input: dict[str, str] | None = None):
        """Request a manual MAC address when HA cannot determine it."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mac = _normalize_mac(user_input[CONF_MAC])
            if mac is None:
                errors["base"] = "invalid_mac"
            else:
                return self._async_create_config_entry(mac)
        return self.async_show_form(
            step_id="mac",
            data_schema=vol.Schema({vol.Required(CONF_MAC): str}),
            errors=errors,
            description_placeholders={"host": self._host or ""},
        )

    def _async_create_config_entry(self, mac: str):
        if self._host is None or self._info is None:
            raise RuntimeError("MAC step was entered without a successful probe")
        if any(
            _normalize_mac(entry.data.get(CONF_MAC)) == mac
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        ):
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(
            title=self._host,
            data={CONF_HOST: self._host, CONF_MAC: mac, CONF_INFO: self._info},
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
        if entry.data[CONF_HOST] == new_host:
            return self.async_abort(reason="already_configured")
        old_host = entry.data[CONF_HOST]
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_HOST: new_host, CONF_MAC: mac}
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
            mac = _normalize_mac(user_input[CONF_MAC])
            if mac is None:
                errors["base"] = "invalid_mac"
            else:
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={
                        **self.config_entry.data,
                        CONF_HOST: user_input[CONF_HOST].strip(),
                        CONF_MAC: mac,
                    },
                )
                return self.async_create_entry(title="", data={})
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST, default=self.config_entry.data[CONF_HOST]
                    ): str,
                    vol.Required(
                        CONF_MAC, default=self.config_entry.data[CONF_MAC]
                    ): str,
                }
            ),
            errors=errors,
        )
