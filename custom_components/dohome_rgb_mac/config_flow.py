"""Configuration and DHCP flow for DoHome RGB Using MAC Address."""

from __future__ import annotations

import asyncio
import logging
from typing import override

import voluptuous as vol
from dohome.api import discover
from dohome.exc.base import DoHomeException
from dohome.transport import UDPBroadcast
from dohome.types.device import DeviceType, encode_device_id
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .const import CONF_HOST, CONF_INFO, CONF_MAC, DOMAIN
from .coordinator import DoHomeCoordinator

_LOGGER = logging.getLogger(__name__)
DISCOVERY_TIMEOUT = 5
CONF_DISCOVER = "discover"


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
        self._discovered: dict[str, tuple[str, dict[str, object], str]] = {}

    @staticmethod
    async def _async_probe(host: str) -> dict[str, object]:
        coordinator = DoHomeCoordinator(host, None)
        return await coordinator.async_get_device_info()

    async def _async_discover_by_mac(
        self, mac: str
    ) -> tuple[str, dict[str, object]] | None:
        """Locate an already-online lamp with DoHome's native UDP discovery."""
        transport = UDPBroadcast(read_timeout=2)
        try:
            async with asyncio.timeout(DISCOVERY_TIMEOUT):
                responses = await discover(transport)
        except (TimeoutError, OSError, ValueError) as err:
            _LOGGER.debug("DoHome UDP discovery did not complete: %s", err)
            return None
        finally:
            transport.close()

        # Only devices that answer the DoHome broadcast are contacted. This is
        # protocol discovery, not a scan across addresses on the local network.
        for response in responses:
            host = response.get("sta_ip")
            if not isinstance(host, str) or not host:
                continue
            try:
                async with asyncio.timeout(DISCOVERY_TIMEOUT):
                    info = await self._async_probe(host)
            except (
                TimeoutError,
                DoHomeException,
                OSError,
                asyncio.IncompleteReadError,
                ValueError,
            ):
                continue
            if _mac_from_device_info(info) == mac:
                return host, info
        return None

    async def _async_discover_lights(self) -> int:
        """Discover and validate compatible DoHome light devices on the LAN."""
        transport = UDPBroadcast(read_timeout=2)
        try:
            async with asyncio.timeout(DISCOVERY_TIMEOUT):
                responses = await discover(transport)
        except (TimeoutError, OSError, ValueError) as err:
            _LOGGER.debug("DoHome UDP discovery did not complete: %s", err)
            return 0
        finally:
            transport.close()

        self._discovered.clear()
        for response in responses:
            host = response.get("sta_ip")
            if not isinstance(host, str) or not host:
                continue
            try:
                async with asyncio.timeout(DISCOVERY_TIMEOUT):
                    info = await self._async_probe(host)
                hardware = info["hardware"]
                mac = _mac_from_device_info(info)
            except (
                KeyError,
                TimeoutError,
                DoHomeException,
                OSError,
                asyncio.IncompleteReadError,
                ValueError,
            ):
                continue
            if not isinstance(hardware, dict) or mac is None:
                continue
            if hardware.get("type") not in DeviceType:
                continue
            try:
                device_id = encode_device_id(hardware)
            except (KeyError, ValueError):
                continue
            self._discovered[device_id] = (host, info, mac)
        return len(self._discovered)

    @override
    async def async_step_user(self, user_input: dict[str, str] | None = None):
        """Request a reachable IP address or hostname."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_DISCOVER):
                if await self._async_discover_lights():
                    return await self.async_step_discovery()
                errors["base"] = "no_devices_found"
            host = user_input.get(CONF_HOST, "").strip()
            provided_mac = _normalize_mac(user_input.get(CONF_MAC))
            if user_input.get(CONF_DISCOVER):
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
                unique_id = encode_device_id(self._info["hardware"])
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self._async_create_config_entry(provided_mac)
            elif host:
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
                    mac = provided_mac or _mac_from_device_info(info)
                    if mac:
                        return self._async_create_config_entry(mac)
                    return await self.async_step_mac()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_HOST): str,
                    vol.Optional(CONF_MAC): str,
                    vol.Optional(CONF_DISCOVER, default=False): bool,
                }
            ),
            errors=errors,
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
            device_id: f"{info['hardware']['type']} (…{mac[-5:]})"
            for device_id, (_, info, mac) in self._discovered.items()
        }
        return self.async_show_form(
            step_id="discovery",
            data_schema=vol.Schema({vol.Required("device"): vol.In(choices)}),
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
            if mac is None:
                errors["base"] = "invalid_mac"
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
                    self.hass.config_entries.async_update_entry(
                        self.config_entry,
                        data=new_data,
                        unique_id=encode_device_id(info["hardware"]),
                    )
                    await self.hass.config_entries.async_reload(
                        self.config_entry.entry_id
                    )
                    return self.async_create_entry(title="", data={})
        current_host = self.config_entry.data.get(CONF_HOST, "")
        current_mac = self.config_entry.data.get(CONF_MAC, "")
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=current_host): str,
                    vol.Required(CONF_MAC, default=current_mac): str,
                }
            ),
            errors=errors,
        )
