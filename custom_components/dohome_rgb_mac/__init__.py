"""DoHome RGB Using MAC Address integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import CONF_HOST, CONF_INFO, CONF_MAC, DOMAIN
from .coordinator import DoHomeCoordinator

PLATFORMS = [Platform.LIGHT]
type DoHomeConfigEntry = ConfigEntry["DoHomeRuntimeData"]


@dataclass(slots=True)
class DoHomeRuntimeData:
    """Runtime-only state for one config entry."""

    coordinator: DoHomeCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: DoHomeConfigEntry) -> bool:
    """Set up the integration without waiting for the light to be reachable."""
    if CONF_INFO not in entry.data:
        # A MAC-first entry has not located its lamp yet. Registering this
        # network connection lets the supported DHCP matcher route the next
        # lease event here, without creating a placeholder light entity.
        dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, entry.unique_id or entry.data[CONF_MAC])},
            connections={(dr.CONNECTION_NETWORK_MAC, entry.data[CONF_MAC])},
            manufacturer="DoHome",
            name="DoHome device awaiting discovery",
        )
        return True
    entry.runtime_data = DoHomeRuntimeData(
        coordinator=DoHomeCoordinator(entry.data[CONF_HOST], entry.data[CONF_INFO])
    )
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: DoHomeConfigEntry) -> None:
    """Recreate the TCP client when host or MAC options are changed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: DoHomeConfigEntry) -> bool:
    """Unload platforms for an entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
