"""Reading a recording: the 1 Hz grid, the checks on heart rate and speed, the terrain."""

import json
from datetime import UTC, datetime

import numpy as np
import pytest

from modules.training_status.engine import analysis, quality, terrain
from modules.training_status.engine import track as track_model

from .helpers import track
from .test_robustness import all_finite

HR_MAX = 190.0
START = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)


def build(times, sport="running", has_strap=True, **columns):
    times = np.array(times, dtype=float)
    return track_model.build(
        START, sport, "generic", has_strap, times, {k: np.array(v, float) for k, v in columns.items()}
    )


def test_a_hole_longer_than_fifteen_seconds_stays_empty():
    times = [*range(0, 101), *range(120, 201)]
    t = build(times, hr=[140.0] * len(times), speed=[3.0] * len(times))
    assert t.n == 201
    assert not t.recorded[101:120].any()
    assert t.recorded[:101].all() and t.recorded[120:].all()
    assert np.isnan(t.hr[101:120]).all() and np.isnan(t.speed[101:120]).all()


def test_a_short_hole_is_interpolated():
    times = [*range(0, 101), *range(110, 201)]
    hr = [120.0] * 101 + [140.0] * 91
    t = build(times, hr=hr)
    assert t.recorded.all()
    assert t.hr[105] == pytest.approx(130.0)


def test_smart_recording_every_few_seconds_fills_the_grid():
    times = list(range(0, 400, 4))
    t = build(times, hr=[140.0] * 100, speed=[3.0] * 100)
    assert t.n == 397 and t.recorded.all() and not np.isnan(t.speed).any()


def test_foot_cadence_is_doubled_and_cycling_cadence_is_not():
    times = list(range(60))
    assert build(times, cad=[85.0] * 60).cad[30] == 170.0
    assert build(times, sport="cycling", cad=[85.0] * 60).cad[30] == 85.0


def test_heart_rate_source():
    times = list(range(60))
    assert build(times, hr=[140.0] * 60).hr_source == "strap"
    assert build(times, has_strap=False, hr=[140.0] * 60).hr_source == "optical"
    assert build(times, speed=[3.0] * 60).hr_source == "none"
    # a zero is a dropped reading, not a heart rate
    assert build(times, hr=[0.0] * 60).hr_source == "none"


def test_repeated_timestamps_are_dropped():
    t = build([0, 1, 1, 2, 3], hr=[100.0, 110.0, 999.0, 120.0, 130.0])
    assert list(t.hr) == [100.0, 110.0, 120.0, 130.0]


def test_streams_without_distance_rebuild_it_from_speed():
    seconds = {float(i): 3.0 for i in range(100)}
    t = track_model.from_streams(START, "running", "generic", {"speed": seconds, "hr": dict.fromkeys(seconds, 140.0)})
    assert t.dist[-1] == pytest.approx(300.0)
    assert t.hr_source == "optical"
    assert track_model.from_streams(START, "running", "generic", {"hr": {0.0: 140.0}}) is None


def test_a_pause_is_not_counted_in_the_duration():
    times = [*range(0, 600), *range(900, 1500)]
    n = len(times)
    t = build(times, hr=[140.0] * n, speed=[3.0] * n, dist=list(np.arange(n) * 3.0), cad=[85.0] * n)
    result = analysis.analyse(t, HR_MAX)
    assert result.minutes == pytest.approx(20.0, abs=0.1)
    assert sum(result.hr_seconds.values()) == pytest.approx(1200, abs=2)
    assert all_finite(result.to_dict())


@pytest.mark.parametrize(("bpm", "flagged"), [(HR_MAX + 8, False), (HR_MAX + 9, True), (35, False), (34, True)])
def test_heart_rate_outside_the_plausible_range_is_rejected(bpm, flagged):
    q = quality.assess(track(600, hr=bpm), HR_MAX)
    assert ("range" in q.hr_flags) is flagged
    assert q.hr_score == (0.0 if flagged else 1.0)


def test_a_heart_rate_spike_is_set_aside_without_losing_the_session():
    t = track(1200)
    t.hr[600:605] = 185.0
    q = quality.assess(t, HR_MAX)
    assert not q.hr_ok[600:605].any()
    assert q.hr_score > 0.98


def test_a_frozen_heart_rate_while_the_pace_changes_is_rejected():
    t = track(1200)
    t.hr = 140.0 + 3 * np.sin(np.arange(1200) / 20)
    t.hr[300:500] = 150.0
    t.speed[300:500] = 3.0 + np.sin(np.arange(200) / 8)
    q = quality.assess(t, HR_MAX)
    assert q.hr_flags.get("flat", 0) > 100


def test_a_steady_heart_rate_at_a_steady_pace_is_kept():
    assert "flat" not in quality.assess(track(1200), HR_MAX).hr_flags


def test_missing_heart_rate_lowers_the_score():
    t = track(1000)
    t.hr[:250] = np.nan
    q = quality.assess(t, HR_MAX)
    assert q.hr_flags["missing"] == 250
    assert q.hr_score == pytest.approx(0.75)


def test_speed_beyond_what_a_runner_can_do_is_rejected():
    t = track(600)
    t.speed[300:320] = 12.0
    q = quality.assess(t, HR_MAX)
    assert not q.speed_ok[300:320].any()
    assert q.speed_flags["range"] == 20
    assert q.speed_ok[:290].all()


def test_standing_still_is_not_moving():
    t = track(600)
    t.speed[200:300] = 0.0
    t.cad[200:300] = 0.0
    q = quality.assess(t, HR_MAX)
    assert not q.moving[200:300].any()
    assert q.moving.sum() == 500


def test_cadence_without_speed_is_flagged():
    t = track(600)
    t.speed[200:300] = 0.0
    assert quality.assess(t, HR_MAX).speed_flags["no_speed"] == 100


def test_ride_without_speed_counts_as_moving():
    t = track(600, sport="cycling")
    t.speed = np.full(600, np.nan)
    q = quality.assess(t, HR_MAX)
    assert q.moving.all() and q.hr_score == 1.0


def test_gradient_is_capped():
    t = track(900)
    t.ele = 100.0 + 0.6 * t.dist
    grade = terrain.gradient(t.ele, t.dist)
    assert grade.max() == terrain.MAX_GRADE
    t.ele = 100.0 - 0.6 * t.dist
    assert terrain.gradient(t.ele, t.dist).min() == -terrain.MAX_GRADE


def test_gradient_of_a_steady_climb():
    t = track(900)
    t.ele = 100.0 + 0.05 * t.dist
    assert terrain.gradient(t.ele, t.dist)[100:800] == pytest.approx(0.05, abs=1e-3)


def test_gradient_is_zero_when_standing():
    t = track(300, speed=0.0)
    t.ele = np.linspace(100, 130, 300)
    assert (terrain.gradient(t.ele, t.dist) == 0).all()


def test_cost_of_running_against_minetti_by_hand():
    assert terrain.minetti_cost(np.array([0.0]))[0] == pytest.approx(3.6)
    # 155.4 i^5 - 30.4 i^4 - 43.3 i^3 + 46.3 i^2 + 19.5 i + 3.6 at i = 0.1
    assert terrain.minetti_cost(np.array([0.1]))[0] == pytest.approx(5.9682, abs=1e-4)
    assert terrain.minetti_cost(np.array([0.6]))[0] == terrain.minetti_cost(np.array([0.45]))[0]
    assert terrain.minetti_cost(np.array([-0.1]))[0] < 3.6


def test_flat_equivalent_speed():
    speed = np.array([3.0, 3.0, 3.0])
    out = terrain.grade_adjusted_speed(speed, np.array([0.0, 0.1, -0.1]))
    assert out[0] == pytest.approx(3.0)
    assert out[1] > 3.0 > out[2]


def test_ascent_counts_real_climbs_and_ignores_ripples():
    assert terrain.ascent(np.linspace(100, 200, 1200)) == pytest.approx(100, abs=3)
    assert terrain.ascent(100 + 0.5 * np.sin(np.arange(1200) / 3)) == 0.0
    up_and_down = np.concatenate([np.linspace(100, 150, 600), np.linspace(150, 100, 600), np.linspace(100, 150, 600)])
    assert terrain.ascent(up_and_down) == pytest.approx(100, abs=6)
    assert terrain.ascent(np.full(100, np.nan)) == 0.0


def test_an_altitude_jump_taints_the_seconds_around_it():
    t = track(600)
    t.ele[300:] += 40.0
    suspect = terrain.suspect_altitude(t.ele, t.dist)
    assert suspect[280:320].all()
    assert not suspect[:200].any() and not suspect[400:].any()


def empty(t, *names):
    for name in names:
        setattr(t, name, np.full(t.n, np.nan))
    return t


def stopped(t):
    t.speed[:] = 0.0
    t.cad[:] = 0.0
    return t


@pytest.mark.parametrize(
    "recording",
    [
        track(1800),
        track(30),
        track(2),
        empty(track(1800), "hr"),
        empty(track(1800), "speed", "dist"),
        empty(track(1800), "ele"),
        empty(track(1800), "cad"),
        empty(track(1800), "hr", "speed", "dist", "ele", "cad", "temp"),
        stopped(track(900)),
        track(1800, sport="strength"),
        empty(track(1800, sport="cycling"), "cad", "ele"),
        track(1800, speed=11.0),
        track(1800, hr=230.0),
    ],
    ids=[
        "plain",
        "short",
        "two samples",
        "no hr",
        "no speed",
        "no altitude",
        "no cadence",
        "nothing",
        "stopped",
        "strength",
        "ride",
        "too fast",
        "hr too high",
    ],
)
def test_no_recording_gives_a_figure_that_is_not_finite(recording):
    result = analysis.analyse(recording, HR_MAX).to_dict()
    assert all_finite(result)
    json.dumps(result, allow_nan=False)
    assert 0.0 <= result["hr_score"] <= 1.0 and 0.0 <= result["speed_score"] <= 1.0
    assert result["distance"] >= 0.0 and result["minutes"] >= 0.0


def intervals(hr_in_reps: float) -> track_model.Track:
    """Slow jogging with four fast two-minute repetitions run on a much longer stride at the same cadence."""
    recording = track(1800, speed=2.6, hr=135.0)
    recording.cad[:] = 165.0
    for start in (300, 600, 900, 1200):
        recording.speed[start : start + 120] = 4.8
        recording.hr[start : start + 120] = hr_in_reps
    recording.dist[:] = np.cumsum(recording.speed)
    return recording


def test_repetitions_with_the_heart_rate_up_are_not_a_gps_fault():
    q = quality.assess(intervals(hr_in_reps=165.0), HR_MAX)
    assert q.speed_flags.get("stride", 0) == 0
    assert q.speed_ok[300:420].all()


def test_a_long_stride_with_a_flat_heart_rate_stays_suspect():
    q = quality.assess(intervals(hr_in_reps=135.0), HR_MAX)
    assert q.speed_flags["stride"] >= 400
    assert not q.speed_ok[320:400].any()
