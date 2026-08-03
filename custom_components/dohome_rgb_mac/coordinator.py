"""Connection management for a DoHome light.

The client is deliberately recreated when Home Assistant reloads an entry after
a DHCP address change.  This keeps the entity unique ID stable while ensuring
that no protocol state remains attached to the old address.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import monotonic
from typing import TypeVar

from dohome.api import APIClient
from dohome.exc import PayloadTooLong
from dohome.exc.base import DoHomeException
from dohome.transport import TCPStream
from dohome.transport.constants import MESSAGE_MAX_SIZE, PORT_TCP
from dohome.types.device import DeviceInfo as APIDeviceInfo
from dohome.types.light import LightState

_LOGGER = logging.getLogger(__name__)
_ResultT = TypeVar("_ResultT")
CONNECTION_TIMEOUT = 10
PROBE_CONNECT_TIMEOUT = 2.5
PROBE_READ_TIMEOUT = 4.5
PROBE_MAX_RESPONSE_BYTES = 256


@dataclass(slots=True)
class ProtocolProbeTelemetry:
    """Non-secret wire-level facts collected for one discovery probe."""

    host: str
    tcp_connected: bool = False
    connect_duration_ms: int | None = None
    write_succeeded: bool = False
    bytes_received: int = 0
    response_hex: str | None = None
    response_text: str | None = None
    failure_reasons: list[str] = field(default_factory=list)

    def add_failure(self, reason: str) -> None:
        """Remember one explicit failure category without duplicating it."""
        if reason not in self.failure_reasons:
            self.failure_reasons.append(reason)


class DiagnosticTCPStream(TCPStream):
    """The upstream TCPStream handshake with safe DEBUG instrumentation.

    The discovery probe still uses ``APIClient.get_device_info`` and therefore
    sends the upstream command 4 and runs the upstream JSON/parser sequence.
    This subclass only exposes connection timing and the bounded raw response.
    """

    def __init__(self, host: str, telemetry: ProtocolProbeTelemetry) -> None:
        super().__init__(
            host,
            connect_timeout=PROBE_CONNECT_TIMEOUT,
            request_timeout=PROBE_READ_TIMEOUT,
            resend_attempts=1,
        )
        self._telemetry = telemetry

    async def _try_send(self, payload: bytes) -> bytes:
        """Perform the same send/read sequence as dohome-api's TCPStream."""
        if len(payload) > MESSAGE_MAX_SIZE:
            raise PayloadTooLong(len(payload))

        started = monotonic()
        try:
            async with asyncio.timeout(self._connect_timeout):
                reader, writer = await asyncio.open_connection(self._host, PORT_TCP)
        except TimeoutError:
            self._telemetry.add_failure("connection_timeout")
            raise
        except ConnectionRefusedError:
            self._telemetry.add_failure("connection_refused")
            raise
        except OSError:
            self._telemetry.add_failure("unexpected_disconnect")
            raise

        self._telemetry.tcp_connected = True
        self._telemetry.connect_duration_ms = round((monotonic() - started) * 1000)
        _LOGGER.debug(
            "DoHome candidate %s:%d accepted TCP connection in %d ms",
            self._host,
            PORT_TCP,
            self._telemetry.connect_duration_ms,
        )
        writer.write(payload)
        try:
            async with asyncio.timeout(self._request_timeout):
                await writer.drain()
                self._telemetry.write_succeeded = True
                _LOGGER.debug(
                    "DoHome protocol probe write succeeded for %s", self._host
                )
                data = await reader.read(MESSAGE_MAX_SIZE)
        except TimeoutError:
            self._telemetry.add_failure("read_timeout")
            raise
        except (ConnectionError, asyncio.IncompleteReadError):
            self._telemetry.add_failure("unexpected_disconnect")
            raise
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                self._telemetry.add_failure("unexpected_disconnect")

        self._telemetry.bytes_received = len(data)
        if not data:
            self._telemetry.add_failure("unexpected_disconnect")
            _LOGGER.debug(
                "DoHome candidate %s closed the socket without a response",
                self._host,
            )
            return data

        sample = data[:PROBE_MAX_RESPONSE_BYTES]
        self._telemetry.response_hex = sample.hex()
        self._telemetry.response_text = sample.decode("utf-8", errors="replace")
        _LOGGER.debug(
            "Received %d bytes from DoHome candidate %s", len(data), self._host
        )
        _LOGGER.debug(
            "DoHome candidate %s raw response hex: %s", self._host, sample.hex()
        )
        _LOGGER.debug(
            "DoHome candidate %s raw response text: %r",
            self._host,
            self._telemetry.response_text,
        )
        return data


class DoHomeCoordinator:
    """Serialize access to one local DoHome TCP client."""

    def __init__(
        self,
        host: str,
        info: APIDeviceInfo | None,
        probe_telemetry: ProtocolProbeTelemetry | None = None,
    ) -> None:
        self.host = host
        self.info = info
        transport = (
            DiagnosticTCPStream(host, probe_telemetry)
            if probe_telemetry is not None
            else TCPStream(host)
        )
        self._client = APIClient(transport)
        self._lock = asyncio.Lock()
        self.available = False

    @property
    def connection_state(self) -> str:
        """Return a non-sensitive connection state for diagnostics."""
        return "connected" if self.available else "disconnected"

    async def async_get_device_info(self) -> APIDeviceInfo:
        """Read device information with a bounded connection attempt."""
        return await self._async_call(self._client.get_device_info)

    async def async_get_state(self) -> LightState:
        """Read the current light state."""
        return await self._async_call(self._client.get_state)

    async def async_set_power(self, enabled: bool) -> None:
        """Set power."""
        await self._async_call(lambda: self._client.set_power(enabled))

    async def async_set_white(self, kelvin: int, brightness: int) -> None:
        """Set white mode."""
        await self._async_call(lambda: self._client.set_white(kelvin, brightness))

    async def async_set_color(
        self, color: tuple[int, int, int], brightness: int
    ) -> None:
        """Set RGB mode."""
        await self._async_call(lambda: self._client.set_color(color, brightness))

    async def _async_call(
        self, operation: Callable[[], Awaitable[_ResultT]]
    ) -> _ResultT:
        """Run one protocol operation and expose connection state."""
        async with self._lock:
            try:
                async with asyncio.timeout(CONNECTION_TIMEOUT):
                    result = await operation()
            except (TimeoutError, DoHomeException, OSError) as err:
                self.available = False
                _LOGGER.debug("DoHome device is temporarily unavailable: %s", err)
                raise
            self.available = True
            return result
