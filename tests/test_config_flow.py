"""Tests for manual setup and DHCP address changes."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from dohome.types.device import DeviceType, encode_device_id
from homeassistant.config_entries import ConfigEntry
from homeassistant.data_entry_flow import FlowResultType

from custom_components.dohome_rgb_mac.config_flow import _normalize_mac
from custom_components.dohome_rgb_mac.const import (
    CONF_HOST,
    CONF_INFO,
    CONF_MAC,
    DOMAIN,
)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("AA:BB:CC:DD:EE:FF", "AA:BB:CC:DD:EE:FF"),
        ("aa-bb-cc-dd-ee-ff", "AA:BB:CC:DD:EE:FF"),
        ("aabbccddeeff", "AA:BB:CC:DD:EE:FF"),
        ("not-a-mac", None),
    ],
)
def test_mac_normalization(source, expected):
    """All common input formats use one Home Assistant representation."""
    assert _normalize_mac(source) == expected


async def test_manual_flow_requests_mac_when_not_discoverable(hass, mock_dohome_client):
    """A reachable lamp without a safe MAC lookup moves to fallback step."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_HOST: "192.0.2.10"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "mac"


async def test_manual_flow_rejects_invalid_mac(hass, mock_dohome_client):
    """Fallback validation rejects an invalid MAC."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_HOST: "192.0.2.10"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_MAC: "invalid"}
    )
    assert result["errors"]["base"] == "invalid_mac"


async def test_manual_timeout_shows_clear_error(hass):
    """Connection timeouts are distinguishable from connection refusal."""
    with patch(
        "custom_components.dohome_rgb_mac.config_flow.DoHomeCoordinator.async_get_device_info",
        new=AsyncMock(side_effect=TimeoutError),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_HOST: "192.0.2.10"}
        )
    assert result["errors"]["base"] == "timeout"


async def test_network_discovery_lists_validated_lights(hass):
    """An explicit discovery only lists a DoHome device that passes TCP validation."""
    info = {
        "hardware": {
            "mac": "AA:BB:CC:DD:EE:FF",
            "type": DeviceType.RGBW_BULB,
            "chip": "ESP",
            "sid": "stable-sid",
        }
    }
    transport = MagicMock()
    with (
        patch(
            "custom_components.dohome_rgb_mac.config_flow.UDPBroadcast",
            return_value=transport,
        ),
        patch(
            "custom_components.dohome_rgb_mac.config_flow.discover",
            new=AsyncMock(return_value=[{"sta_ip": "192.0.2.10"}]),
        ),
        patch(
            "custom_components.dohome_rgb_mac.config_flow.DoHomeRGBMacConfigFlow._async_probe",
            new=AsyncMock(return_value=info),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={"discover": True}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery"
    assert transport.close.called

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"device": encode_device_id(info["hardware"])},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.0.2.10"
    assert result["data"][CONF_MAC] == "AA:BB:CC:DD:EE:FF"


async def test_network_discovery_reports_when_no_lamp_is_found(hass):
    """An explicit discovery leaves the user on the form when nothing replies."""
    with patch(
        "custom_components.dohome_rgb_mac.config_flow.DoHomeRGBMacConfigFlow._async_discover_lights",
        new=AsyncMock(return_value=0),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={"discover": True}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "no_devices_found"


async def test_dhcp_new_address_updates_existing_entry(hass):
    """A known MAC updates host once and reloads the same entry."""
    entry = ConfigEntry(
        version=1,
        minor_version=1,
        domain=DOMAIN,
        title="lamp",
        data={CONF_HOST: "192.0.2.10", CONF_MAC: "AA:BB:CC:DD:EE:FF", CONF_INFO: {}},
        source="user",
        unique_id="hardware-id",
        discovery_keys=None,
        options={},
        subentries_data={},
    )
    entry.add_to_hass(hass)
    discovery = type(
        "Discovery", (), {"macaddress": "aabbccddeeff", "ip": "192.0.2.20"}
    )()
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "dhcp"}, data=discovery
        )
    assert result["reason"] == "address_updated"
    assert entry.data[CONF_HOST] == "192.0.2.20"
    reload.assert_awaited_once_with(entry.entry_id)


async def test_options_flow_without_host_shows_empty_host(hass):
    """A MAC-only entry opens Configure without attempting direct key access."""
    entry = ConfigEntry(
        version=1,
        minor_version=1,
        domain=DOMAIN,
        title="AA:BB:CC:DD:EE:FF",
        data={CONF_MAC: "AA:BB:CC:DD:EE:FF"},
        source="user",
        unique_id="mac_AA:BB:CC:DD:EE:FF",
        discovery_keys=None,
        options={},
        subentries_data={},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"


async def test_options_flow_saves_host_and_reloads(hass):
    """Manual completion preserves MAC, stores host and reloads the entry."""
    entry = ConfigEntry(
        version=1,
        minor_version=1,
        domain=DOMAIN,
        title="lamp",
        data={CONF_MAC: "AA:BB:CC:DD:EE:FF"},
        source="user",
        unique_id="mac_AA:BB:CC:DD:EE:FF",
        discovery_keys=None,
        options={},
        subentries_data={},
    )
    entry.add_to_hass(hass)
    info = {
        "hardware": {"mac": "AA:BB:CC:DD:EE:FF", "type": 1, "chip": "ESP"},
        "version": "1.0",
    }
    with (
        patch(
            "custom_components.dohome_rgb_mac.config_flow.DoHomeRGBMacConfigFlow._async_probe",
            new=AsyncMock(return_value=info),
        ),
        patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload,
    ):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={CONF_HOST: "192.0.2.10", CONF_MAC: "aabbccddeeff"},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data[CONF_HOST] == "192.0.2.10"
    assert entry.data[CONF_MAC] == "AA:BB:CC:DD:EE:FF"
    assert entry.data[CONF_INFO] == info
    reload.assert_awaited_once_with(entry.entry_id)
