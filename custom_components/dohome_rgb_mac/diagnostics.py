"""Diagnostics support for DoHome RGB Using MAC Address."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.json import JSONValue

from . import DoHomeRuntimeData
from .const import CONF_HOST, CONF_MAC, INTEGRATION_VERSION


def _redact_mac(mac: str) -> str:
    """Show enough of a MAC to correlate reports without disclosing it."""
    try:
        normalized = format_mac(mac)
    except ValueError:
        return "unknown"
    return f"**:**:**:{normalized[-8:]}"


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[DoHomeRuntimeData]
) -> dict[str, JSONValue]:
    """Return non-sensitive integration diagnostics."""
    runtime = entry.runtime_data
    info = runtime.coordinator.info or {}
    hardware = info.get("hardware", {})
    return {
        "entry_id": entry.entry_id,
        "host": entry.data.get(CONF_HOST),
        "mac": _redact_mac(entry.data.get(CONF_MAC, "unknown")),
        "connection_state": runtime.coordinator.connection_state,
        "device": {
            "model_type": str(hardware.get("type", "unknown")),
            "firmware_version": str(info.get("version", "unknown")),
        },
        "integration_version": INTEGRATION_VERSION,
    }
