"""Tests for manual setup and DHCP address changes."""

from unittest.mock import AsyncMock, patch

import pytest
from dohome.types.device import DeviceType, encode_device_id
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dohome_rgb_mac.config_flow import (
    DoHomeRGBMacConfigFlow,
    _normalize_mac,
)
from custom_components.dohome_rgb_mac.const import (
    CONF_HOST,
    CONF_INFO,
    CONF_MAC,
    CONF_SUBNET,
    DOMAIN,
)
from custom_components.dohome_rgb_mac.discovery import (
    DiscoveredDevice,
    DiscoveryReport,
    DiscoveryResult,
)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("AA:BB:CC:DD:EE:FF", "aa:bb:cc:dd:ee:ff"),
        ("aa-bb-cc-dd-ee-ff", "aa:bb:cc:dd:ee:ff"),
        ("aabbccddeeff", "aa:bb:cc:dd:ee:ff"),
        ("not-a-mac", None),
    ],
)
def test_mac_normalization(source, expected):
    """All common input formats use one Home Assistant representation."""
    assert _normalize_mac(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("192.168.1.42/24", "192.168.1.0/24"),
        ("10.12.0.0/16", "10.12.0.0/16"),
        ("", None),
    ],
)
def test_optional_subnet_is_normalized(source, expected):
    """The optional CIDR accepts only a network suitable for local discovery."""
    subnet = DoHomeRGBMacConfigFlow._parse_subnet(source)
    assert (str(subnet) if subnet else None) == expected


@pytest.mark.parametrize("source", ["8.8.8.0/24", "2001:db8::/64", "invalid"])
def test_optional_subnet_rejects_invalid_or_non_private_value(source):
    """Discovery must not be redirected to public or malformed networks."""
    with pytest.raises(ValueError):
        DoHomeRGBMacConfigFlow._parse_subnet(source)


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
        },
        "version": "1.0",
    }
    device_id = encode_device_id(info["hardware"])
    discovery_result = DiscoveryResult(
        devices={
            device_id: DiscoveredDevice(
                host="192.0.2.10",
                info=info,
                mac="AA:BB:CC:DD:EE:FF",
                device_id=device_id,
                sources={"dhcp"},
            )
        },
        report=DiscoveryReport(dhcp_records=12, validated_devices=1),
    )
    with patch(
        "custom_components.dohome_rgb_mac.config_flow.DoHomeDiscoveryEngine.async_discover",
        new=AsyncMock(return_value=discovery_result),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={"deep_discover": True}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery"
    assert result["description_placeholders"]["dhcp"] == "12"
    assert result["description_placeholders"]["found"] == "1"
    assert any(
        "AA:BB:CC:DD:EE:FF" in choice
        for choice in result["data_schema"].schema[
            next(iter(result["data_schema"].schema))
        ].container.values()
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"device": device_id},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "DoHome 192.0.2.10"
    assert result["data"][CONF_HOST] == "192.0.2.10"
    assert result["data"][CONF_MAC] == "aa:bb:cc:dd:ee:ff"


async def test_deep_discovery_is_explicit(hass):
    """The active subnet search runs only when its own option is selected."""
    with patch(
        "custom_components.dohome_rgb_mac.config_flow.DoHomeDiscoveryEngine.async_discover",
        new=AsyncMock(
            return_value=DiscoveryResult({}, DiscoveryReport(scanned_hosts=254))
        ),
    ) as discover_lights:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={"deep_discover": True}
        )

    discover_lights.assert_awaited_once_with(deep=True, extra_subnet=None)
    assert result["errors"]["base"] == "no_devices_found"
    assert result["description_placeholders"]["scanned"] == "254"


async def test_network_discovery_uses_optional_subnet(hass):
    """A user-selected CIDR is passed to the discovery engine."""
    with patch(
        "custom_components.dohome_rgb_mac.config_flow.DoHomeDiscoveryEngine.async_discover",
        new=AsyncMock(return_value=DiscoveryResult({}, DiscoveryReport())),
    ) as discover_lights:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={
                "deep_discover": True,
                "subnet": "192.168.88.10/24",
            },
        )

    discover_lights.assert_awaited_once_with(
        deep=True, extra_subnet=DoHomeRGBMacConfigFlow._parse_subnet("192.168.88.0/24")
    )
    assert result["errors"]["base"] == "no_devices_found"


async def test_network_discovery_rejects_invalid_optional_subnet(hass):
    """Invalid subnets do not start a discovery operation."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"deep_discover": True, "subnet": "not-a-network"},
    )

    assert result["errors"]["base"] == "invalid_subnet"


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
            result["flow_id"], user_input={"deep_discover": True}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "no_devices_found"


async def test_network_discovery_filters_existing_device(hass):
    """A discovered MAC already in this domain is not offered a second time."""
    info = {
        "hardware": {
            "mac": "AA:BB:CC:DD:EE:FF",
            "type": DeviceType.RGBW_BULB,
            "chip": "ESP",
            "sid": "stable-sid",
        },
        "version": "1.0",
    }
    device_id = encode_device_id(info["hardware"])
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Existing lamp",
        data={CONF_HOST: "192.0.2.10", CONF_MAC: "aa-bb-cc-dd-ee-ff", CONF_INFO: info},
        source="user",
        unique_id=device_id,
        options={},
    )
    entry.add_to_hass(hass)
    discovery_result = DiscoveryResult(
        devices={
            device_id: DiscoveredDevice(
                host="192.0.2.10",
                info=info,
                mac="aa:bb:cc:dd:ee:ff",
                device_id=device_id,
                sources={"deep_scan"},
            )
        },
        report=DiscoveryReport(validated_devices=1),
    )
    with patch(
        "custom_components.dohome_rgb_mac.config_flow.DoHomeDiscoveryEngine.async_discover",
        new=AsyncMock(return_value=discovery_result),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={"deep_discover": True}
        )

    assert result["errors"]["base"] == "all_devices_configured"
    assert result["description_placeholders"]["already_configured"] == "1"


async def test_dhcp_new_address_updates_existing_entry(hass):
    """A known MAC updates host once and reloads the same entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="lamp",
        data={CONF_HOST: "192.0.2.10", CONF_MAC: "AA:BB:CC:DD:EE:FF", CONF_INFO: {}},
        source="user",
        unique_id="hardware-id",
        options={},
    )
    entry.add_to_hass(hass)
    discovery = type(
        "Discovery", (), {"macaddress": "aabbccddeeff", "ip": "192.0.2.20"}
    )()
    with (
        patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload,
        patch(
            "custom_components.dohome_rgb_mac.config_flow.DoHomeRGBMacConfigFlow._async_probe",
            new=AsyncMock(side_effect=TimeoutError),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "dhcp"}, data=discovery
        )
    assert result["reason"] == "address_updated"
    assert entry.data[CONF_HOST] == "192.0.2.20"
    assert entry.title == "DoHome 192.0.2.20"
    reload.assert_awaited_once_with(entry.entry_id)


async def test_options_flow_without_host_shows_empty_host(hass):
    """A MAC-only entry opens Configure without attempting direct key access."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="AA:BB:CC:DD:EE:FF",
        data={CONF_MAC: "AA:BB:CC:DD:EE:FF"},
        source="user",
        unique_id="mac_AA:BB:CC:DD:EE:FF",
        options={},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"


async def test_options_flow_saves_host_and_reloads(hass):
    """Manual completion preserves MAC, stores host and reloads the entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="lamp",
        data={CONF_MAC: "AA:BB:CC:DD:EE:FF"},
        source="user",
        unique_id="mac_AA:BB:CC:DD:EE:FF",
        options={},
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
            user_input={
                CONF_HOST: "192.0.2.10",
                CONF_MAC: "aabbccddeeff",
                CONF_SUBNET: "192.168.70.12/24",
            },
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data[CONF_HOST] == "192.0.2.10"
    assert entry.title == "DoHome 192.0.2.10"
    assert entry.data[CONF_MAC] == "aa:bb:cc:dd:ee:ff"
    assert entry.data[CONF_SUBNET] == "192.168.70.0/24"
    assert entry.data[CONF_INFO] == info
    reload.assert_awaited_once_with(entry.entry_id)
