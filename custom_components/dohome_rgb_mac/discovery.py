"""Layered local discovery for DoHome lights."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network, ip_address, ip_network

from dohome.api import discover
from dohome.exc import (
    CommandCodeInvalid,
    CommandCodeNotFound,
    ResponseCodeInvalid,
    ResponseCodeNotFound,
)
from dohome.exc.base import DoHomeException
from dohome.transport import UDPBroadcast
from dohome.types.device import DeviceType, encode_device_id
from homeassistant.components import dhcp, network
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac

from .const import DOHOME_TCP_PORT
from .coordinator import ProtocolProbeTelemetry

_LOGGER = logging.getLogger(__name__)

DISCOVERY_READ_TIMEOUT = 5
DISCOVERY_TIMEOUT = DISCOVERY_READ_TIMEOUT + 2
PORT_CHECK_TIMEOUT = 0.75
PROBE_TIMEOUT = 8
PORT_CHECK_CONCURRENCY = 64
PROBE_CONCURRENCY = 8
MAX_SCAN_HOSTS_PER_NETWORK = 1024
MAX_TOTAL_SCAN_HOSTS = 2048
GLOBAL_BROADCAST_ADDRESS = "255.255.255.255"

type DeviceInfo = dict[str, object]
type ProbeDevice = Callable[[str, ProtocolProbeTelemetry], Awaitable[DeviceInfo]]


class UnsupportedDoHomeResponseError(ValueError):
    """The protocol replied, but not as a compatible DoHome light."""


def normalize_mac(value: str | None) -> str | None:
    """Normalize a MAC using Home Assistant's canonical helper."""
    if not value:
        return None
    formatted = format_mac(value.strip())
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", formatted):
        return None
    return formatted


def mac_from_device_info(info: DeviceInfo) -> str | None:
    """Extract and normalize the hardware MAC returned by DoHome."""
    for key in ("mac", "mac_address", "macaddress"):
        value = info.get(key)
        if isinstance(value, str) and (mac := normalize_mac(value)):
            return mac
    hardware = info.get("hardware")
    if not isinstance(hardware, dict):
        return None
    for key in ("mac", "mac_address", "macaddress"):
        value = hardware.get(key)
        if isinstance(value, str) and (mac := normalize_mac(value)):
            return mac
    return None


def mask_mac(mac: str | None) -> str:
    """Return a MAC safe for logs and discovery labels."""
    if mac is None:
        return "unknown"
    return f"**:**:**:{mac[-8:]}"


@dataclass(slots=True)
class DiscoveryReport:
    """Non-sensitive counters describing one discovery run."""

    dhcp_records: int = 0
    tracker_candidates: int = 0
    broadcast_targets: int = 0
    udp_responses: int = 0
    candidate_hosts: int = 0
    tcp_open_hosts: int = 0
    probed_hosts: int = 0
    rejected_hosts: int = 0
    scanned_hosts: int = 0
    skipped_networks: int = 0
    validated_devices: int = 0
    already_configured: int = 0
    valid_protocol_responses: int = 0
    failure_counts: dict[str, int] = field(default_factory=dict)
    enabled_networks: tuple[str, ...] = ()
    scanned_networks: tuple[str, ...] = ()
    broadcast_targets_detail: tuple[str, ...] = ()

    def add_failure(self, reason: str) -> None:
        """Count one explicit, user-actionable candidate rejection reason."""
        self.rejected_hosts += 1
        self.failure_counts[reason] = self.failure_counts.get(reason, 0) + 1

    def placeholders(self) -> dict[str, str]:
        """Return values suitable for config-flow description placeholders."""
        return {
            "dhcp": str(self.dhcp_records),
            "trackers": str(self.tracker_candidates),
            "broadcasts": str(self.broadcast_targets),
            "udp": str(self.udp_responses),
            "candidates": str(self.candidate_hosts),
            "open_ports": str(self.tcp_open_hosts),
            "probed": str(self.probed_hosts),
            "rejected": str(self.rejected_hosts),
            "scanned": str(self.scanned_hosts),
            "skipped": str(self.skipped_networks),
            "found": str(self.validated_devices),
            "already_configured": str(self.already_configured),
            "valid_responses": str(self.valid_protocol_responses),
            "connection_refused": str(self.failure_counts.get("connection_refused", 0)),
            "connection_timeout": str(self.failure_counts.get("connection_timeout", 0)),
            "read_timeout": str(self.failure_counts.get("read_timeout", 0)),
            "invalid_packet": str(self.failure_counts.get("invalid_packet", 0)),
            "unsupported_response": str(
                self.failure_counts.get("unsupported_response", 0)
            ),
            "missing_fields": str(self.failure_counts.get("missing_fields", 0)),
            "parse_error": str(self.failure_counts.get("parse_error", 0)),
            "unexpected_disconnect": str(
                self.failure_counts.get("unexpected_disconnect", 0)
            ),
            "library_exception": str(
                self.failure_counts.get("library_exception", 0)
            ),
            "unknown_error": str(self.failure_counts.get("unknown_error", 0)),
            "networks": ", ".join(self.enabled_networks) or "none",
            "scanned_networks": ", ".join(self.scanned_networks) or "none",
            "broadcast_targets_detail": ", ".join(self.broadcast_targets_detail)
            or "none",
        }


@dataclass(slots=True)
class DiscoveredDevice:
    """A device accepted only after a successful DoHome handshake."""

    host: str
    info: DeviceInfo
    mac: str
    device_id: str
    sources: set[str] = field(default_factory=set)


@dataclass(slots=True)
class DiscoveryResult:
    """Devices and report produced by layered discovery."""

    devices: dict[str, DiscoveredDevice]
    report: DiscoveryReport


class DoHomeDiscoveryEngine:
    """Discover DoHome lights without shell commands or privileged access."""

    def __init__(self, hass: HomeAssistant, probe: ProbeDevice) -> None:
        self._hass = hass
        self._probe = probe
        self._report = DiscoveryReport()
        self._candidates: dict[str, set[str]] = {}

    async def async_discover(
        self,
        *,
        deep: bool = False,
        target_mac: str | None = None,
        extra_subnet: IPv4Network | None = None,
    ) -> DiscoveryResult:
        """Run passive, protocol, and optionally bounded active discovery."""
        normalized_target = normalize_mac(target_mac)
        adapters = await network.async_get_adapters(self._hass)
        ipv4_networks = self._ipv4_networks(adapters)
        if extra_subnet is not None and extra_subnet not in ipv4_networks:
            ipv4_networks.append(extra_subnet)
        self._report.enabled_networks = tuple(str(ip_net) for ip_net in ipv4_networks)

        self._add_dhcp_candidates()
        self._add_tracker_candidates()
        await self._add_udp_candidates(ipv4_networks)
        if deep:
            self._add_subnet_candidates(ipv4_networks)

        self._report.candidate_hosts = len(self._candidates)
        open_hosts = await self._async_find_open_dohome_ports(self._candidates)
        devices = await self._async_validate_hosts(open_hosts, normalized_target)
        self._report.validated_devices = len(devices)

        _LOGGER.debug(
            "DoHome discovery completed: DHCP=%d trackers=%d broadcasts=%d "
            "UDP=%d candidates=%d scanned=%d TCP-open=%d probed=%d "
            "rejected=%d found=%d networks=%s scanned-networks=%s",
            self._report.dhcp_records,
            self._report.tracker_candidates,
            self._report.broadcast_targets,
            self._report.udp_responses,
            self._report.candidate_hosts,
            self._report.scanned_hosts,
            self._report.tcp_open_hosts,
            self._report.probed_hosts,
            self._report.rejected_hosts,
            self._report.validated_devices,
            self._report.enabled_networks,
            self._report.scanned_networks,
        )
        _LOGGER.debug(
            "DoHome protocol validation summary: valid=%d failures=%s",
            self._report.valid_protocol_responses,
            self._report.failure_counts,
        )
        return DiscoveryResult(devices, self._report)

    def _add_candidate(self, host: str | None, source: str) -> None:
        """Add a usable IPv4 candidate once while retaining its sources."""
        if not host:
            return
        try:
            address = ip_address(host)
        except ValueError:
            return
        if not isinstance(address, IPv4Address):
            return
        if address.is_loopback or address.is_link_local or address.is_unspecified:
            return
        self._candidates.setdefault(str(address), set()).add(source)

    def _add_dhcp_candidates(self) -> None:
        """Use Home Assistant's official current DHCP discovery cache."""
        get_discoveries = getattr(dhcp, "async_discovered_service_info", None)
        if get_discoveries is None:
            _LOGGER.debug(
                "This Home Assistant version does not expose the DHCP cache API"
            )
            return
        service_infos = get_discoveries(self._hass)
        self._report.dhcp_records = len(service_infos)
        for service_info in service_infos:
            self._add_candidate(service_info.ip, "dhcp")
        _LOGGER.debug(
            "Loaded %d record(s) from the Home Assistant DHCP cache",
            self._report.dhcp_records,
        )

    def _add_tracker_candidates(self) -> None:
        """Use IP attributes already exposed by device trackers when available."""
        count = 0
        for state in self._hass.states.async_all("device_tracker"):
            for key in ("ip", "ip_address"):
                value = state.attributes.get(key)
                if isinstance(value, str):
                    before = len(self._candidates)
                    self._add_candidate(value, "device_tracker")
                    if len(self._candidates) > before:
                        count += 1
                    break
        self._report.tracker_candidates = count
        _LOGGER.debug("Loaded %d new candidate(s) from device trackers", count)

    @staticmethod
    def _ipv4_networks(adapters: list[dict[str, object]]) -> list[IPv4Network]:
        """Return unique enabled IPv4 networks selected in Home Assistant."""
        networks: dict[str, IPv4Network] = {}
        for adapter in adapters:
            if not adapter.get("enabled"):
                continue
            ipv4 = adapter.get("ipv4")
            if not isinstance(ipv4, list):
                continue
            for ip_info in ipv4:
                if not isinstance(ip_info, dict):
                    continue
                address = ip_info.get("address")
                prefix = ip_info.get("network_prefix")
                if not isinstance(address, str) or not isinstance(prefix, int):
                    continue
                try:
                    ip_net = ip_network(f"{address}/{prefix}", strict=False)
                except ValueError:
                    continue
                if not isinstance(ip_net, IPv4Network):
                    continue
                if ip_net.is_loopback or ip_net.is_link_local or ip_net.is_multicast:
                    continue
                networks[str(ip_net)] = ip_net
        return list(networks.values())

    async def _add_udp_candidates(self, networks: list[IPv4Network]) -> None:
        """Broadcast native DoHome discovery on every enabled IPv4 network."""
        targets = {str(ip_net.broadcast_address) for ip_net in networks}
        targets.add(GLOBAL_BROADCAST_ADDRESS)
        self._report.broadcast_targets = len(targets)
        self._report.broadcast_targets_detail = tuple(sorted(targets))

        results = await asyncio.gather(
            *(self._async_broadcast(target) for target in sorted(targets))
        )
        responses = [response for result in results for response in result]
        self._report.udp_responses = len(responses)
        for response in responses:
            host = response.get("sta_ip")
            if isinstance(host, str):
                self._add_candidate(host, "udp")

    async def _async_broadcast(self, target: str) -> list[dict[str, str]]:
        """Send one bounded native DoHome broadcast to a directed target."""
        transport: UDPBroadcast | None = None
        try:
            transport = UDPBroadcast(host=target, read_timeout=DISCOVERY_READ_TIMEOUT)
            _LOGGER.debug("Sending DoHome UDP discovery broadcast to %s", target)
            async with asyncio.timeout(DISCOVERY_TIMEOUT):
                responses = await discover(transport)
        except (TimeoutError, OSError, ValueError) as err:
            _LOGGER.debug("DoHome UDP discovery to %s failed: %s", target, err)
            return []
        finally:
            if transport is not None:
                transport.close()
        _LOGGER.debug(
            "DoHome UDP discovery at %s received %d response(s)",
            target,
            len(responses),
        )
        return responses

    def _add_subnet_candidates(self, networks: list[IPv4Network]) -> None:
        """Add hosts from reasonably sized local networks for opt-in scanning."""
        remaining = MAX_TOTAL_SCAN_HOSTS
        scanned_networks: list[str] = []
        for ip_net in networks:
            host_count = max(ip_net.num_addresses - 2, 0)
            if host_count > MAX_SCAN_HOSTS_PER_NETWORK or host_count > remaining:
                self._report.skipped_networks += 1
                _LOGGER.debug(
                    "Skipping deep discovery on %s because it contains %d hosts",
                    ip_net,
                    host_count,
                )
                continue
            for host in ip_net.hosts():
                self._add_candidate(str(host), "deep_scan")
            self._report.scanned_hosts += host_count
            scanned_networks.append(str(ip_net))
            remaining -= host_count
        self._report.scanned_networks = tuple(scanned_networks)

    async def _async_find_open_dohome_ports(
        self, candidates: dict[str, set[str]]
    ) -> dict[str, set[str]]:
        """Check the DoHome TCP port with bounded concurrency and no payload."""
        semaphore = asyncio.Semaphore(PORT_CHECK_CONCURRENCY)

        async def _check(host: str) -> tuple[str, bool]:
            async with semaphore:
                try:
                    async with asyncio.timeout(PORT_CHECK_TIMEOUT):
                        connected_at = asyncio.get_running_loop().time()
                        _, writer = await asyncio.open_connection(host, DOHOME_TCP_PORT)
                except (TimeoutError, OSError):
                    return host, False
                elapsed_ms = round(
                    (asyncio.get_running_loop().time() - connected_at) * 1000
                )
                _LOGGER.debug(
                    "DoHome candidate %s:%d accepted TCP connection in %d ms",
                    host,
                    DOHOME_TCP_PORT,
                    elapsed_ms,
                )
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
                return host, True

        checks = await asyncio.gather(*(_check(host) for host in candidates))
        open_hosts = {host: candidates[host] for host, is_open in checks if is_open}
        self._report.tcp_open_hosts = len(open_hosts)
        _LOGGER.debug(
            "DoHome TCP port %d is open on %d candidate host(s)",
            DOHOME_TCP_PORT,
            len(open_hosts),
        )
        return open_hosts

    async def _async_validate_hosts(
        self, hosts: dict[str, set[str]], target_mac: str | None
    ) -> dict[str, DiscoveredDevice]:
        """Accept only hosts completing a compatible DoHome handshake."""
        semaphore = asyncio.Semaphore(PROBE_CONCURRENCY)

        def _reason_for_exception(
            err: Exception, telemetry: ProtocolProbeTelemetry
        ) -> str:
            if telemetry.failure_reasons:
                return telemetry.failure_reasons[-1]
            if isinstance(err, (UnicodeDecodeError, json.JSONDecodeError)):
                return "invalid_packet"
            if isinstance(err, UnsupportedDoHomeResponseError):
                return "unsupported_response"
            if isinstance(
                err,
                (
                    CommandCodeInvalid,
                    CommandCodeNotFound,
                    ResponseCodeInvalid,
                    ResponseCodeNotFound,
                ),
            ):
                return "unsupported_response"
            if isinstance(err, KeyError):
                return "missing_fields"
            if isinstance(err, ValueError):
                return "parse_error"
            if isinstance(err, asyncio.IncompleteReadError):
                return "unexpected_disconnect"
            if isinstance(err, DoHomeException):
                return "library_exception"
            if isinstance(err, TimeoutError):
                return "read_timeout"
            return "unknown_error"

        async def _validate(host: str) -> DiscoveredDevice | None:
            async with semaphore:
                self._report.probed_hosts += 1
                telemetry = ProtocolProbeTelemetry(host)
                _LOGGER.debug("Starting DoHome protocol probe for %s", host)
                try:
                    async with asyncio.timeout(PROBE_TIMEOUT):
                        info = await self._probe(host, telemetry)
                    _LOGGER.debug(
                        "DoHome protocol response received from %s; fields=%s",
                        host,
                        ",".join(sorted(info)),
                    )
                    hardware = info["hardware"]
                    mac = mac_from_device_info(info)
                    if not isinstance(hardware, dict) or mac is None:
                        raise KeyError("missing hardware identity")
                    if hardware.get("type") not in DeviceType:
                        raise UnsupportedDoHomeResponseError(
                            "unsupported DoHome device type"
                        )
                    device_id = encode_device_id(hardware)
                    self._report.valid_protocol_responses += 1
                except (
                    KeyError,
                    TimeoutError,
                    DoHomeException,
                    OSError,
                    asyncio.IncompleteReadError,
                    ValueError,
                ) as err:
                    reason = _reason_for_exception(err, telemetry)
                    self._report.add_failure(reason)
                    _LOGGER.debug(
                        "Rejected DoHome candidate %s; reason=%s exception=%s: %s; "
                        "TCP=%s write=%s bytes=%d raw_hex=%s",
                        host,
                        reason,
                        type(err).__name__,
                        err,
                        telemetry.tcp_connected,
                        telemetry.write_succeeded,
                        telemetry.bytes_received,
                        telemetry.response_hex or "none",
                    )
                    return None
                if target_mac is not None and mac != target_mac:
                    self._report.add_failure("unsupported_response")
                    _LOGGER.debug(
                        "Rejected DoHome device at %s because MAC %s does not match",
                        host,
                        mask_mac(mac),
                    )
                    return None
                _LOGGER.debug(
                    "Validated compatible DoHome light at %s with MAC %s from %s",
                    host,
                    mask_mac(mac),
                    ",".join(sorted(hosts[host])),
                )
                return DiscoveredDevice(host, info, mac, device_id, hosts[host])

        validated = await asyncio.gather(*(_validate(host) for host in hosts))
        return {device.device_id: device for device in validated if device is not None}
