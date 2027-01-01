"""Light platform for DoHome RGB Using MAC Address."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any, override

from dohome.exc.base import DoHomeException
from dohome.types.constants import KELVIN_MAX, KELVIN_MIN
from dohome.types.device import DeviceType, encode_device_id
from dohome.types.light import LightMode, apply_brightness, dorgb_to_rgb, rgb_to_dorgb
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    LightEntity,
)
from homeassistant.components.light.const import ColorMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo

from . import DoHomeRuntimeData
from .const import CONF_MAC, DEFAULT_SCAN_INTERVAL, DOMAIN

SCAN_INTERVAL = timedelta(seconds=DEFAULT_SCAN_INTERVAL)
type DoHomeConfigEntry = ConfigEntry[DoHomeRuntimeData]


def _normalize_rgb_state(
    raw: tuple[int, int, int],
    brightness: int,
    previous: tuple[int, int, int] | None = None,
) -> tuple[tuple[int, int, int], int]:
    """Separate the DoHome API's scaled channels from color chromaticity."""
    peak = max(raw)
    if peak == 0:
        return previous or (255, 255, 255), 0
    level = max(1, round(peak * brightness / 255))
    rgb = tuple(round(channel * 255 / peak) for channel in raw)
    # At low output levels individual channels are quantized. Retain the
    # last requested hue only if it reproduces the observed device channels.
    if previous and max(previous) == 255 and brightness == 255:
        projected = dorgb_to_rgb(apply_brightness(rgb_to_dorgb(previous), level))
        if projected == raw:
            rgb = previous
    return rgb, level


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DoHomeConfigEntry,
    async_add_entities,
) -> None:
    """Set up the stable light entity even when the device is offline."""
    async_add_entities([DoHomeLightEntity(entry.runtime_data, entry)])


class DoHomeLightEntity(LightEntity):
    """A local DoHome RGB light with a hardware-derived unique ID."""

    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = KELVIN_MIN
    _attr_max_color_temp_kelvin = KELVIN_MAX
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_should_poll = True

    def __init__(
        self, runtime_data: DoHomeRuntimeData, entry: DoHomeConfigEntry
    ) -> None:
        """Initialize device metadata from information saved at enrollment."""
        self._coordinator = runtime_data.coordinator
        self._state_known = False
        info = runtime_data.coordinator.info
        if info is None:
            raise RuntimeError("Config entry is missing cached device information")
        hardware = info["hardware"]
        unique_id = encode_device_id(hardware)
        device_type = DeviceType(hardware["type"])
        self._attr_unique_id = unique_id
        self._attr_available = False
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, unique_id)},
            connections={(CONNECTION_NETWORK_MAC, entry.data[CONF_MAC])},
            manufacturer="DoHome",
            model=device_type.name,
            sw_version=info["version"],
            hw_version=hardware["chip"],
            serial_number=hardware["sid"],
        )

    async def async_update(self) -> None:
        """Poll state; failures leave the existing entity unavailable."""
        try:
            state = await self._coordinator.async_get_state()
        except (TimeoutError, DoHomeException, OSError, asyncio.IncompleteReadError):
            self._attr_available = False
            return
        self._attr_available = True
        self._attr_is_on = state["is_on"]
        if not state["is_on"]:
            return
        if state["mode"] == LightMode.WHITE:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = state["temperature"]
            self._attr_brightness = state["brightness"]
        else:
            raw = state["color"]
            previous = (
                self._attr_rgb_color if self._attr_color_mode == ColorMode.RGB else None
            )
            self._attr_rgb_color, self._attr_brightness = _normalize_rgb_state(
                raw, state["brightness"], previous
            )
            self._attr_color_mode = ColorMode.RGB
        self._state_known = True

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on and apply an optional state."""
        if ATTR_BRIGHTNESS in kwargs:
            self._attr_brightness = kwargs[ATTR_BRIGHTNESS]
        if ATTR_RGB_COLOR in kwargs:
            self._attr_color_mode = ColorMode.RGB
            self._attr_rgb_color = kwargs[ATTR_RGB_COLOR]
            self._state_known = True
        elif ATTR_COLOR_TEMP_KELVIN in kwargs:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = kwargs[ATTR_COLOR_TEMP_KELVIN]
            self._state_known = True
        try:
            if not self._state_known:
                await self._coordinator.async_set_power(True)
            elif self._attr_color_mode == ColorMode.COLOR_TEMP:
                await self._coordinator.async_set_white(
                    self._attr_color_temp_kelvin or KELVIN_MIN,
                    self._attr_brightness or 255,
                )
            else:
                await self._coordinator.async_set_color(
                    self._attr_rgb_color or (255, 255, 255),
                    self._attr_brightness or 255,
                )
        except (TimeoutError, DoHomeException, OSError, asyncio.IncompleteReadError):
            self._attr_available = False
            return
        self._attr_available = True
        self._attr_is_on = True
        self.async_write_ha_state()

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        try:
            await self._coordinator.async_set_power(False)
        except (TimeoutError, DoHomeException, OSError, asyncio.IncompleteReadError):
            self._attr_available = False
            return
        self._attr_available = True
        self._attr_is_on = False
        self.async_write_ha_state()
