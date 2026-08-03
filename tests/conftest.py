"""Shared fixtures."""

from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load this repository's custom component."""
    yield


@pytest.fixture
def mock_dohome_client():
    """Patch the protocol client used by the coordinator."""
    with patch("custom_components.dohome_rgb_mac.coordinator.APIClient") as client:
        client.return_value.get_device_info = AsyncMock(
            return_value={
                "hardware": {"type": 1, "chip": "ESP", "sid": "stable-sid"},
                "version": "1.0",
            }
        )
        client.return_value.get_state = AsyncMock(
            return_value={
                "is_on": True,
                "mode": 0,
                "temperature": 4000,
                "brightness": 100,
                "color": (1, 2, 3),
            }
        )
        client.return_value.set_power = AsyncMock()
        client.return_value.set_white = AsyncMock()
        client.return_value.set_color = AsyncMock()
        yield client.return_value
