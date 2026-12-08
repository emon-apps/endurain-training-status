"""The verdict thresholds match the ones the feature page states."""

import pytest

from modules.training_status import status


@pytest.mark.parametrize(
    ("name", "documented"),
    [
        ("LOAD_HIGH", 1.55),
        ("LOAD_LOW", 0.65),
        ("LOAD_VERY_LOW", 0.3),
        ("VERY_LOW_DAYS", 14),
        ("TREND_UP", 0.05),
        ("TREND_DOWN", -0.10),
        ("IDLE_DAYS", 14),
        ("BREAK_DAYS", 10),
        ("MIN_HISTORY_DAYS", 42),
        ("HOLD_DAYS", 3),
        ("ALERT_CLEAR_DAYS", 2),
        ("INDEX_HOLD_DAYS", 91),
    ],
)
def test_threshold_matches_the_documented_value(name: str, documented: float) -> None:
    """Each threshold equals the value docs/features/training-status.md states for it.

    A threshold change must update that page in the same change.
    """
    value = getattr(status, name)
    assert type(value) is type(documented)
    assert value == documented
