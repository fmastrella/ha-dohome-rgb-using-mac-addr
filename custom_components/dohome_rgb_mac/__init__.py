"""DoHome RGB Using MAC Address integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import CONF_HOST, CONF_INFO, CONF_MAC, DOMAIN
from .coordinator import DoHomeCoordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.LIGHT]
type DoHomeConfigEntry = ConfigEntry["DoHomeRuntimeData"]


@dataclass(slots=True)
class DoHomeRuntimeData:
    """Runtime-only state for one config entry."""

    coordinator: DoHomeCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: DoHomeConfigEntry) -> bool:
    """Set up the integration without waiting for the light to be reachable."""
    host = entry.data.get(CONF_HOST)
    if not host:
        mac = entry.data.get(CONF_MAC)
        if not mac:
            _LOGGER.debug("Config entry %s has no MAC or host", entry.entry_id)
            return True
        _LOGGER.debug("Config entry %s awaiting host configuration", entry.entry_id)
        # A MAC-first entry has not located its lamp yet. Registering this
        # network connection lets the supported DHCP matcher route the next
        # lease event here, without creating a placeholder light entity.
        dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, entry.unique_id or mac)},
            connections={(dr.CONNECTION_NETWORK_MAC, mac)},
            manufacturer="DoHome",
            name="DoHome device awaiting discovery",
        )
        return True
    if CONF_INFO not in entry.data:
        _LOGGER.debug("Config entry %s awaiting device information", entry.entry_id)
        return True
    entry.runtime_data = DoHomeRuntimeData(
        coordinator=DoHomeCoordinator(host, entry.data[CONF_INFO])
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DoHomeConfigEntry) -> bool:
    """Unload platforms for an entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
