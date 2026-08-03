"""Connection management for a DoHome light.

The client is deliberately recreated when Home Assistant reloads an entry after
a DHCP address change.  This keeps the entity unique ID stable while ensuring
that no protocol state remains attached to the old address.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from dohome.api import APIClient
from dohome.exc.base import DoHomeException
from dohome.transport import TCPStream
from dohome.types.device import DeviceInfo as APIDeviceInfo
from dohome.types.light import LightState

_LOGGER = logging.getLogger(__name__)
_ResultT = TypeVar("_ResultT")
CONNECTION_TIMEOUT = 10


class DoHomeCoordinator:
    """Serialize access to one local DoHome TCP client."""

    def __init__(self, host: str, info: APIDeviceInfo | None) -> None:
        self.host = host
        self.info = info
        self._client = APIClient(TCPStream(host))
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
