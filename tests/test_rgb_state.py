"""Regression cases for brightness-scaled DoHome RGB reports."""

import pytest
from dohome.types.light import apply_brightness, dorgb_to_rgb, rgb_to_dorgb

from custom_components.dohome_rgb_mac.light import _normalize_rgb_state


@pytest.mark.parametrize(
    ("raw", "brightness", "expected_color", "expected_brightness"),
    [
        ((5, 0, 1), 255, (255, 0, 51), 5),
        ((1, 0, 0), 255, (255, 0, 0), 1),
        ((255, 0, 0), 255, (255, 0, 0), 255),
        ((128, 64, 32), 128, (255, 128, 64), 64),
    ],
)
def test_normalize_rgb_state(raw, brightness, expected_color, expected_brightness):
    """Report separate chromaticity and effective brightness."""
    assert _normalize_rgb_state(raw, brightness) == (
        expected_color,
        expected_brightness,
    )


@pytest.mark.parametrize(
    "color",
    [(255, 0, 51), (255, 80, 40), (20, 255, 170), (0, 0, 255), (255, 255, 255)],
)
@pytest.mark.parametrize("brightness", [1, 2, 5, 20, 127, 254, 255])
def test_preserve_last_hue_when_quantized(color, brightness):
    """A poll after dimming must not destroy the last requested hue."""
    raw = dorgb_to_rgb(apply_brightness(rgb_to_dorgb(color), brightness))
    normalized, level = _normalize_rgb_state(raw, 255, color)
    assert normalized == color
    assert level == brightness
    assert dorgb_to_rgb(apply_brightness(rgb_to_dorgb(normalized), level)) == raw


def test_external_hue_change_is_not_discarded():
    """A clearly different color should replace the cached hue."""
    assert _normalize_rgb_state((0, 5, 0), 255, (255, 0, 0)) == (
        (0, 255, 0),
        5,
    )
