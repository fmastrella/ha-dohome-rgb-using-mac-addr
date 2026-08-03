"""Tests for layered local DoHome discovery."""

import json
from ipaddress import IPv4Network
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from dohome.types.device import DeviceType

from custom_components.dohome_rgb_mac.coordinator import (
    DiagnosticTCPStream,
    DoHomeCoordinator,
    ProtocolProbeTelemetry,
)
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
    probe.assert_awaited_once()
    assert probe.await_args.args[0] == "192.168.1.40"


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
    probe.assert_awaited_once()
    assert probe.await_args.args[0] == "192.168.50.2"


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


async def test_probe_logs_and_retains_bounded_raw_response():
    """The probe writes first and retains a bounded raw response for DEBUG logs."""
    telemetry = ProtocolProbeTelemetry("192.168.1.42")
    reader = MagicMock()
    reader.read = AsyncMock(return_value=b'{"cmd":4,"res":0,"dev_id":"sample"}')
    writer = _writer()
    writer.drain = AsyncMock()

    with patch(
        "custom_components.dohome_rgb_mac.coordinator.asyncio.open_connection",
        new=AsyncMock(return_value=(reader, writer)),
    ):
        response = await DiagnosticTCPStream("192.168.1.42", telemetry).send(
            b'{"cmd":4}\r\n'
        )

    assert response.startswith(b'{"cmd":4')
    assert telemetry.tcp_connected
    assert telemetry.write_succeeded
    assert telemetry.bytes_received == len(response)
    assert telemetry.response_hex == response.hex()
    assert telemetry.response_text == response.decode()
    writer.write.assert_called_once_with(b'{"cmd":4}\r\n')
    reader.read.assert_awaited_once()


async def test_probe_uses_upstream_get_device_info_handshake():
    """A textual DoHome response is parsed by the unmodified upstream client."""
    telemetry = ProtocolProbeTelemetry("192.168.1.42")
    response = json.dumps(
        {
            "cmd": 4,
            "res": 0,
            "tz": 0,
            "ver": "1.0",
            "dev_id": "aabbccddeeff_DT-WYRGB_ESP",
            "conn": 1,
            "remote": 1,
            "save_off_stat": 0,
            "repeater": 0,
            "portal": 0,
        },
        separators=(",", ":"),
    ).encode()
    reader = MagicMock()
    reader.read = AsyncMock(return_value=response)
    writer = _writer()
    writer.drain = AsyncMock()

    with patch(
        "custom_components.dohome_rgb_mac.coordinator.asyncio.open_connection",
        new=AsyncMock(return_value=(reader, writer)),
    ):
        info = await DoHomeCoordinator(
            "192.168.1.42", None, probe_telemetry=telemetry
        ).async_get_device_info()

    assert info["hardware"]["type"] is DeviceType.RGBW_BULB
    assert info["hardware"]["mac"] == "aa:bb:cc:dd:ee:ff"
    writer.write.assert_called_once_with(b'{"cmd":4}\r\n')


async def test_missing_hardware_fields_are_reported_separately(hass):
    """A parser result without a hardware identity is not a generic rejection."""
    engine = DoHomeDiscoveryEngine(hass, AsyncMock(return_value={"version": "1.0"}))

    devices = await engine._async_validate_hosts({"192.168.1.42": set()}, None)

    assert devices == {}
    assert engine._report.failure_counts == {"missing_fields": 1}


async def test_rejected_candidates_have_separate_probe_failure_reasons(hass):
    """Two open candidates retain distinct timeout and parse-error reasons."""
    async def _probe(host: str, telemetry: ProtocolProbeTelemetry) -> dict[str, object]:
        if host.endswith(".41"):
            telemetry.add_failure("read_timeout")
            raise TimeoutError
        raise json.JSONDecodeError("invalid JSON", "not-json", 0)

    engine = DoHomeDiscoveryEngine(hass, _probe)
    devices = await engine._async_validate_hosts(
        {"192.168.1.41": {"deep_scan"}, "192.168.1.42": {"deep_scan"}},
        None,
    )

    assert devices == {}
    assert engine._report.probed_hosts == 2
    assert engine._report.rejected_hosts == 2
    assert engine._report.failure_counts == {"read_timeout": 1, "invalid_packet": 1}


async def test_valid_protocol_probe_is_reported_separately(hass):
    """A fully compatible handshake increments valid responses, not rejections."""
    engine = DoHomeDiscoveryEngine(
        hass, AsyncMock(return_value=_device_info())
    )
    devices = await engine._async_validate_hosts(
        {"192.168.1.42": {"deep_scan"}}, None
    )

    assert len(devices) == 1
    assert engine._report.valid_protocol_responses == 1
    assert engine._report.rejected_hosts == 0
