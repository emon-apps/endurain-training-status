"""Simple faults that must not distort the figures or block the analysis."""

import json
import math

import numpy as np
import pytest

from modules.training_status.engine import analysis, efforts, quality
from modules.training_status.service import finite

from .helpers import track

HR_MAX = 190.0


def test_multisport_segment_keeps_its_own_distance():
    t = track(600, speed=3.0)
    t.dist = t.dist + 5653.0  # the file had already covered this before the segment
    result = analysis.analyse(t, HR_MAX)
    assert result.distance == pytest.approx(600 * 3.0, rel=0.01)


def test_distance_of_a_recording_without_distance_is_zero():
    t = track(600)
    t.dist = np.full(t.n, np.nan)
    assert analysis.analyse(t, HR_MAX).distance == 0.0


def test_blocks_without_temperature_hold_no_nan():
    t = track(1800)
    t.temp = np.full(t.n, np.nan)
    result = analysis.analyse(t, HR_MAX)
    assert result.blocks, "a steady strap run should give blocks"
    assert all(block[3] is None for block in result.blocks)
    assert result.temperature is None
    json.dumps(result.to_dict(), allow_nan=False)


def test_finite_replaces_every_non_finite_number():
    cleaned = finite({"a": float("nan"), "b": [1.0, float("inf"), {"c": -float("inf")}], "d": (2, "x"), "e": None})
    assert cleaned == {"a": None, "b": [1.0, None, {"c": None}], "d": [2, "x"], "e": None}
    json.dumps(cleaned, allow_nan=False)


def all_finite(value) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(all_finite(v) for v in value.values())
    if isinstance(value, list):
        return all(all_finite(v) for v in value)
    return True


def test_analysis_of_a_plain_run_is_finite():
    assert all_finite(analysis.analyse(track(1800), HR_MAX).to_dict())


def wrong_altitude(t):
    """Altitude that shoots up 200 m in four minutes while the runner jogs on the flat."""
    t.ele[600:840] = 100.0 + np.linspace(0, 200, 240)
    t.ele[840:] = 300.0
    return t


def test_implausible_altitude_is_flagged_and_gives_no_inflated_effort():
    flat = analysis.analyse(track(1800), HR_MAX)
    result = analysis.analyse(wrong_altitude(track(1800)), HR_MAX)
    assert result.speed_flags.get("grade", 0) > 100
    # the speed itself stays valid, only its gradient correction is dropped
    assert result.speed_score == pytest.approx(flat.speed_score)
    assert max(result.efforts.values(), default=0.0) < 3.3


def test_real_hill_keeps_its_effort():
    t = track(1800)
    t.ele = 100.0 + 0.08 * (t.dist - t.dist[0])  # steady 8 % climb
    result = analysis.analyse(t, HR_MAX)
    assert "grade" not in result.speed_flags
    assert result.efforts[720] > 3.5


def test_effort_run_mostly_on_a_very_steep_slope_is_left_out():
    t = track(1800)
    t.ele = 100.0 + 0.20 * (t.dist - t.dist[0])  # 20 %: plausible, but beyond what the correction is trusted for
    q = quality.assess(t, HR_MAX)
    assert q.grade_ok.all()
    assert efforts.best_efforts(t, q) == ({}, {})


def test_strap_start_check_only_applies_to_runs():
    def session(sport):
        t = track(1500, speed=3.0, hr=120.0, sport=sport)
        t.hr[:120] = 170.0
        return quality.assess(t, HR_MAX).hr_flags

    assert "start_spike" in session("running")
    assert "start_spike" not in session("strength")
