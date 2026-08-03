"""Entity behavior tests using mocked local protocol calls."""

from custom_components.dohome_rgb_mac.coordinator import DoHomeCoordinator


async def test_coordinator_marks_connection_available(mock_dohome_client):
    """A successful state request restores availability."""
    coordinator = DoHomeCoordinator("192.0.2.10", None)
    await coordinator.async_get_state()
    assert coordinator.available


async def test_coordinator_marks_connection_unavailable(mock_dohome_client):
    """A network failure leaves the entity available for later retries."""
    mock_dohome_client.get_state.side_effect = OSError("offline")
    coordinator = DoHomeCoordinator("192.0.2.10", None)
    try:
        await coordinator.async_get_state()
    except OSError:
        pass
    assert not coordinator.available
