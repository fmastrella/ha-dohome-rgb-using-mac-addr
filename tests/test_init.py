"""Tests for config-entry setup states."""

from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dohome_rgb_mac import async_setup_entry
from custom_components.dohome_rgb_mac.const import (
    CONF_HOST,
    CONF_INFO,
    CONF_MAC,
    DOMAIN,
)


async def test_setup_without_host_registers_waiting_device(hass):
    """A MAC-only entry loads without TCP setup or a light entity."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="lamp",
        data={CONF_MAC: "AA:BB:CC:DD:EE:FF"},
        source="user",
        unique_id="mac_AA:BB:CC:DD:EE:FF",
        options={},
    )
    entry.add_to_hass(hass)
    with patch.object(
        hass.config_entries, "async_forward_entry_setups", new=AsyncMock()
    ) as forward:
        assert await async_setup_entry(hass, entry)
    forward.assert_not_awaited()


async def test_setup_with_host_creates_platform(hass):
    """A complete entry forwards setup to create the light platform."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="lamp",
        data={
            CONF_HOST: "192.0.2.10",
            CONF_MAC: "AA:BB:CC:DD:EE:FF",
            CONF_INFO: {},
        },
        source="user",
        unique_id="hardware-id",
        options={},
    )
    entry.add_to_hass(hass)
    with patch.object(
        hass.config_entries, "async_forward_entry_setups", new=AsyncMock()
    ) as forward:
        assert await async_setup_entry(hass, entry)
    forward.assert_awaited_once()
