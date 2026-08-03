"""Tests for layered local DoHome discovery."""

from ipaddress import IPv4Network
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from dohome.types.device import DeviceType

from custom_components.dohome_rgb_mac.discovery import DoHomeDiscoveryEngine


def _device_info(mac: str = "AA:BB:CC:DD:EE:FF") -> dict[str, object]:
    """Return valid mocked DoHome hardware information."""
    return {
        "hardware": {
            "mac": mac,
            "type": DeviceType.RGBW_BULB,
            "chip": "ESP",
            "sid": mac[-5:].replace(":", ""),
        },
        "version": "1.0",
    }


def _writer() -> MagicMock:
    """Return an asyncio writer mock that closes cleanly."""
    writer = MagicMock()
    writer.wait_closed = AsyncMock()
    return writer


async def test_quick_discovery_uses_dhcp_cache(hass):
    """A current DHCP-cache IP is validated without scanning a subnet."""
    probe = AsyncMock(return_value=_device_info())
    with (
        patch(
            "custom_components.dohome_rgb_mac.discovery.dhcp.async_discovered_service_info",
            create=True,
            return_value=[
                SimpleNamespace(
                    ip="192.168.1.40",
                    hostname="dohome",
                    macaddress="aabbccddeeff",
                )
            ],
        ),
        patch(
            "custom_components.dohome_rgb_mac.discovery.network.async_get_adapters",
            new=AsyncMock(return_value=[]),
        ),
        patch.object(
            DoHomeDiscoveryEngine,
            "_async_broadcast",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "custom_components.dohome_rgb_mac.discovery.asyncio.open_connection",
            new=AsyncMock(return_value=(AsyncMock(), _writer())),
        ),
    ):
        result = await DoHomeDiscoveryEngine(hass, probe).async_discover()

    assert len(result.devices) == 1
    assert result.report.dhcp_records == 1
    assert result.report.scanned_hosts == 0
    assert result.report.tcp_open_hosts == 1
    probe.assert_awaited_once_with("192.168.1.40")


async def test_deep_discovery_finds_tcp_only_lamp(hass):
    """Opt-in subnet discovery finds a lamp that sends no UDP response."""
    probe = AsyncMock(return_value=_device_info())

    async def _open_connection(host: str, port: int):
        if host != "192.168.50.2":
            raise OSError
        return AsyncMock(), _writer()

    adapters = [
        {
            "enabled": True,
            "ipv4": [{"address": "192.168.50.1", "network_prefix": 30}],
        }
    ]
    with (
        patch(
            "custom_components.dohome_rgb_mac.discovery.dhcp.async_discovered_service_info",
            create=True,
            return_value=[],
        ),
        patch(
            "custom_components.dohome_rgb_mac.discovery.network.async_get_adapters",
            new=AsyncMock(return_value=adapters),
        ),
        patch.object(
            DoHomeDiscoveryEngine,
            "_async_broadcast",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "custom_components.dohome_rgb_mac.discovery.asyncio.open_connection",
            side_effect=_open_connection,
        ),
    ):
        result = await DoHomeDiscoveryEngine(hass, probe).async_discover(deep=True)

    assert len(result.devices) == 1
    assert result.report.enabled_networks == ("192.168.50.0/30",)
    assert result.report.scanned_networks == ("192.168.50.0/30",)
    assert result.report.broadcast_targets_detail == (
        "192.168.50.3",
        "255.255.255.255",
    )
    assert result.report.scanned_hosts == 2
    assert result.report.tcp_open_hosts == 1
    probe.assert_awaited_once_with("192.168.50.2")


async def test_deep_discovery_skips_large_network(hass):
    """Active discovery refuses an unexpectedly broad local network."""
    adapters = [
        {
            "enabled": True,
            "ipv4": [{"address": "10.0.0.5", "network_prefix": 16}],
        }
    ]
    with (
        patch(
            "custom_components.dohome_rgb_mac.discovery.dhcp.async_discovered_service_info",
            create=True,
            return_value=[],
        ),
        patch(
            "custom_components.dohome_rgb_mac.discovery.network.async_get_adapters",
            new=AsyncMock(return_value=adapters),
        ),
        patch.object(
            DoHomeDiscoveryEngine,
            "_async_broadcast",
            new=AsyncMock(return_value=[]),
        ),
    ):
        result = await DoHomeDiscoveryEngine(hass, AsyncMock()).async_discover(
            deep=True
        )

    assert result.report.scanned_hosts == 0
    assert result.report.skipped_networks == 1
    assert result.devices == {}


async def test_discovery_includes_user_supplied_subnet(hass):
    """A private subnet supplied in the config flow is included explicitly."""
    with (
        patch(
            "custom_components.dohome_rgb_mac.discovery.dhcp.async_discovered_service_info",
            create=True,
            return_value=[],
        ),
        patch(
            "custom_components.dohome_rgb_mac.discovery.network.async_get_adapters",
            new=AsyncMock(return_value=[]),
        ),
        patch.object(
            DoHomeDiscoveryEngine,
            "_async_broadcast",
            new=AsyncMock(return_value=[]),
        ),
    ):
        result = await DoHomeDiscoveryEngine(hass, AsyncMock()).async_discover(
            extra_subnet=IPv4Network("192.168.77.0/30")
        )

    assert result.report.enabled_networks == ("192.168.77.0/30",)
    assert result.report.broadcast_targets_detail == (
        "192.168.77.3",
        "255.255.255.255",
    )
