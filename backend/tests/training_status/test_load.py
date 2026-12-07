"""Session load and its daily averages, against figures worked out by hand."""

import math
from datetime import timedelta

import numpy as np
import pytest

from modules.training_status import load, status

from .helpers import HR_MAX, TODAY, activity, computation, label_of, nights

HR_REST = status.DEFAULT_HR_REST


def test_trimp_of_a_constant_heart_rate_matches_the_formula():
    # Banister: minutes x reserve share x 0.64 x exp(1.92 x reserve share)
    share = (140 - HR_REST) / (HR_MAX - HR_REST)
    by_hand = 50 * share * 0.64 * math.exp(1.92 * share)
    comp = computation([activity(TODAY, 1, minutes=50, bpm=140)])
    assert by_hand == pytest.approx(70.7, abs=0.1)
    assert comp.activities[0].trimp == pytest.approx(by_hand)
    assert comp.activities[0].method == "strap"


def test_trimp_uses_the_coefficients_of_the_sex():
    athlete = load.Athlete(HR_MAX, HR_REST, "female")
    share = 0.5
    assert load.trimp_rate(np.array([share]), "female")[0] == pytest.approx(share * 0.86 * math.exp(1.67 * share))
    assert status.trimp_from_histogram({120: 600}, athlete) == pytest.approx(10 * share * 0.86 * math.exp(1.67 * share))


def test_heart_rate_outside_the_reserve_is_clipped():
    athlete = load.Athlete(HR_MAX, HR_REST)
    assert list(load.reserve_fraction(np.array([40.0, HR_REST, HR_MAX, 200.0]), athlete)) == [0.0, 0.0, 1.0, 1.0]
    assert status.trimp_from_histogram({40: 3600}, athlete) == 0.0


def test_resting_heart_rate_comes_from_the_nights_before_the_session():
    nights = [status.HealthDay(TODAY - timedelta(days=i), resting_hr=44.0) for i in range(10)]
    low_rest = computation([activity(TODAY, 1)], nights).activities[0].trimp
    default = computation([activity(TODAY, 1)]).activities[0].trimp
    assert low_rest > default


def test_average_of_a_constant_series_tends_to_that_value():
    out = load.ewma(np.full(400, 80.0), 42)
    assert out[41] == pytest.approx(80.0 * (1 - math.exp(-1)), rel=1e-6)
    assert out[-1] == pytest.approx(80.0, rel=1e-3)
    assert (np.diff(out) > 0).all()


def test_a_day_without_activity_only_lets_the_average_decay():
    comp = computation([activity(TODAY - timedelta(days=2), 1), activity(TODAY, 2)])
    series = comp.daily_series()
    assert series["daily"][1] == 0.0
    assert series["long"][1] == pytest.approx(series["long"][0] * math.exp(-1 / 42))
    assert series["short"][1] == pytest.approx(series["short"][0] * math.exp(-1 / 7))


def test_two_sessions_on_one_day_add_up():
    morning = activity(TODAY, 1, minutes=40, bpm=135)
    evening = activity(TODAY, 2, minutes=30, bpm=150)
    comp = computation([morning, evening])
    series = comp.daily_series()
    assert len(series["daily"]) == 1
    assert series["daily"][0] == pytest.approx(morning.trimp + evening.trimp)
    # independent errors add in quadrature, not linearly
    decay = math.exp(-1 / 42)
    sigma = math.hypot(morning.trimp * 0.05, evening.trimp * 0.05)
    assert series["long_sd"][0] == pytest.approx((1 - decay) * sigma)


def test_constant_error_gives_a_bounded_error_on_the_average():
    decay = math.exp(-1 / 42)
    out = load.ewma_sigma(np.full(2000, 10.0), 42)
    assert out[-1] == pytest.approx(10.0 * math.sqrt((1 - decay) / (1 + decay)), rel=1e-6)


def test_activity_without_heart_rate_takes_the_usual_rate_of_its_sport():
    known = [activity(TODAY - timedelta(days=i), i, minutes=50, bpm=140) for i in (6, 4, 2)]
    blind = activity(TODAY, 99, minutes=25, hr_seconds={}, hr_source="none")
    comp = computation([*known, blind])
    assert blind.method == "typical"
    assert blind.uncertainty == load.UNCERTAINTY["typical"]
    assert blind.trimp == pytest.approx(known[0].trimp / 2)
    assert comp.daily_series()["estimated"][-1] == pytest.approx(blind.trimp)


def assumed_load(minutes: float, share: float) -> float:
    return minutes * float(load.trimp_rate(np.array([share]), "male")[0])


def test_activity_without_heart_rate_and_without_history_takes_an_assumed_effort():
    swim = activity(TODAY, 1, minutes=40, sport="swimming", hr_seconds={}, hr_source="none")
    comp = computation([swim])
    assert swim.method == "assumed"
    assert swim.trimp == pytest.approx(assumed_load(40, 0.65))
    assert swim.uncertainty == 0.50
    assert comp.daily_series()["estimated"][-1] == pytest.approx(swim.trimp)
    assert np.isfinite(comp.daily_series()["long"]).all()


def test_sports_outside_the_endurance_ones_assume_a_lighter_effort():
    walk = activity(TODAY, 1, minutes=60, sport="walking", hr_seconds={}, hr_source="none")
    computation([walk])
    assert walk.method == "assumed"
    assert walk.trimp == pytest.approx(assumed_load(60, 0.40))


def test_heart_rate_history_older_than_the_window_is_not_borrowed():
    old = activity(TODAY - timedelta(days=status.TYPICAL_WINDOW_DAYS + 1), 1, sport="swimming", bpm=120)
    swim = activity(TODAY, 2, minutes=40, sport="swimming", hr_seconds={}, hr_source="none")
    computation([old, swim])
    assert swim.method == "assumed"
    assert swim.trimp == pytest.approx(assumed_load(40, 0.65))


def test_a_recent_heart_rate_history_comes_before_the_assumed_effort():
    known = activity(TODAY - timedelta(days=10), 1, minutes=50, sport="swimming", bpm=120)
    swim = activity(TODAY, 2, minutes=25, sport="swimming", hr_seconds={}, hr_source="none")
    computation([known, swim])
    assert swim.method == "typical"
    assert swim.trimp == pytest.approx(known.trimp / 2)


def test_an_athlete_without_any_heart_rate_has_a_low_confidence():
    blind = [
        activity(TODAY - timedelta(days=i), i + 1, hr_seconds={}, hr_source="none", hr_score=0.0) for i in range(20)
    ]
    comp = computation(blind, nights())
    series = comp.daily_series()
    assert series["daily"].sum() > 0
    assert series["estimated"].sum() == pytest.approx(series["daily"].sum())
    assert label_of(comp)[0]["confidence"] == "low"


def test_other_sports_do_not_lend_their_rate():
    ride = activity(TODAY - timedelta(days=2), 1, sport="cycling", bpm=170)
    with_ride = activity(TODAY, 2, hr_seconds={}, hr_source="none")
    alone = activity(TODAY, 2, hr_seconds={}, hr_source="none")
    computation([ride, with_ride])
    computation([alone])
    assert with_ride.trimp == pytest.approx(alone.trimp)


def test_partly_measured_heart_rate_is_scaled_to_the_whole_session():
    full = activity(TODAY, 1, minutes=50, bpm=140)
    partial = activity(TODAY, 2, minutes=50, hr_seconds={140: 40 * 60})
    computation([full, partial])
    assert partial.method == "repaired"
    assert partial.trimp == pytest.approx(full.trimp)


def test_too_little_heart_rate_is_not_extrapolated():
    known = activity(TODAY - timedelta(days=1), 1, minutes=50, bpm=120)
    partial = activity(TODAY, 2, minutes=50, hr_seconds={180: 20 * 60})
    computation([known, partial])
    assert partial.method == "typical"
    assert partial.trimp == pytest.approx(known.trimp)


def test_short_heart_rate_gaps_are_bridged_and_long_ones_left_empty():
    hr = np.linspace(120.0, 180.0, 300)
    valid = np.ones(300, dtype=bool)
    valid[50:70] = False
    valid[150:190] = False
    out = load.fill_short_gaps(np.where(valid, hr, 0.0), valid, np.ones(300, dtype=bool))
    assert out[50:70] == pytest.approx(hr[50:70])
    assert np.isnan(out[150:190]).all()


def test_a_gap_at_the_start_is_not_invented():
    valid = np.ones(100, dtype=bool)
    valid[:10] = False
    out = load.fill_short_gaps(np.full(100, 140.0), valid, np.ones(100, dtype=bool))
    assert np.isnan(out[:10]).all()
