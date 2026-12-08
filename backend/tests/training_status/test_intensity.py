"""The intensity card: time in each zone against an ordinary four weeks, and the days the plan counts as sessions."""

from datetime import date, timedelta

import numpy as np
import pytest

from modules.training_status import service, status

from .helpers import HR_MAX, TODAY, activity, steady_history

LEVEL = float(np.log(4.0))
START = TODAY - timedelta(days=status.BALANCE_DAYS)
# Heart rates that fall one in each zone of the default thresholds, checked by `zones_of`.
EASY, STEADY, HARD = 120, 160, 185


def zones_of(activities, level: float | None = LEVEL):
    comp = status.StatusComputation(list(activities), [], HR_MAX, "male", TODAY)
    comp.compute_loads()
    thresholds = comp.thresholds(level)
    assert thresholds["lt1_hr"] < STEADY <= thresholds["lt2_hr"] < HARD
    assert thresholds["lt1_hr"] >= EASY
    return comp, thresholds


def anchor(blocks: int) -> status.Activity:
    """The first activity, far enough back for that many periods, itself outside them."""
    return activity(START - timedelta(days=28 * blocks), 1, bpm=EASY)


def test_quiet_periods_count_as_zero_in_the_usual_time():
    runs = [
        anchor(6),
        activity(START - timedelta(days=5), 2, minutes=60, hr_seconds={EASY: 3000, STEADY: 600}),
        activity(START - timedelta(days=60), 3, minutes=60, hr_seconds={EASY: 2400, HARD: 1200}),
        activity(START - timedelta(days=120), 4, minutes=60, hr_seconds={STEADY: 3600}),
    ]
    comp, thresholds = zones_of(runs)
    usual = comp.usual_intensity(thresholds)
    assert usual is not None
    assert usual["weeks"] == 24
    assert usual["seconds"] == pytest.approx([5400 / 6, 4200 / 6, 1200 / 6])


def test_no_usual_time_on_a_short_history():
    comp, thresholds = zones_of(steady_history(days=60))
    assert comp.usual_intensity(thresholds) is None


def test_the_usual_time_needs_no_level():
    fast = activity(START - timedelta(days=5), 2, hr_seconds={EASY: 1800, STEADY: 1200}, gap_seconds={60: 900})
    comp, thresholds = zones_of([anchor(3), fast], level=None)
    assert thresholds["lt2_speed"] is None
    usual = comp.usual_intensity(thresholds)
    assert usual is not None
    assert usual["seconds"] == pytest.approx([1800 / 3, 1200 / 3, 0.0])


def test_the_window_and_the_usual_time_split_one_run_alike():
    # Fifteen minutes faster than the threshold speed with a heart rate that stayed under it: the pace moves them up.
    def tempo(day: date, activity_id: int) -> status.Activity:
        return activity(day, activity_id, hr_seconds={EASY: 1800, STEADY: 1200}, gap_seconds={60: 900})

    runs = [anchor(3), tempo(TODAY - timedelta(days=27), 2), tempo(TODAY - timedelta(days=28), 3)]
    comp, thresholds = zones_of(runs)
    assert thresholds["lt2_speed"] < 6.0
    window = comp.intensity(thresholds, 4)["seconds"]
    usual = comp.usual_intensity(thresholds)
    assert usual is not None
    assert window == pytest.approx([1800, 300, 900])
    assert [3 * s for s in usual["seconds"]] == pytest.approx(window)


def session_days(extra):
    body, _, _ = service.compute_status([*steady_history(), *extra], [], HR_MAX, "profile", "male", TODAY)
    return body["intensity"]["session_days"]


def hills(day: date, activity_id: int) -> status.Activity:
    """Short climbs the watch labelled as repetitions, at an easy heart rate and an easy pace."""
    return activity(day, activity_id, minutes=40, repetition_seconds=320.0)


def test_no_session_no_day():
    assert session_days([]) == {"count": 0, "last_day": None}


def test_repetitions_labelled_by_the_watch_make_a_session_day():
    day = TODAY - timedelta(days=3)
    assert session_days([hills(day, 1001)]) == {"count": 1, "last_day": day.isoformat()}


def test_two_sessions_on_one_day_are_one_day():
    day = TODAY - timedelta(days=5)
    assert session_days([hills(day, 1001), hills(day, 1002)]) == {"count": 1, "last_day": day.isoformat()}


def test_today_counts():
    earlier = TODAY - timedelta(days=10)
    assert session_days([hills(earlier, 1001), hills(TODAY, 1002)]) == {"count": 2, "last_day": TODAY.isoformat()}


def test_the_days_are_the_last_four_weeks_today_included():
    oldest = TODAY - timedelta(days=status.BALANCE_DAYS - 1)
    assert session_days([hills(oldest, 1001)]) == {"count": 1, "last_day": oldest.isoformat()}
    assert session_days([hills(oldest - timedelta(days=1), 1001)]) == {"count": 0, "last_day": None}
