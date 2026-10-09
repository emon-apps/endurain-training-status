"""The engine decides what each card may say, so that two cards never give opposite advice."""

from datetime import timedelta

import pytest

from .helpers import TODAY, computation, label_of, nights, steady_history


def low_hrv_week(health):
    for h in health:
        if (TODAY - h.day).days < 7:
            h.hrv *= 0.7
    return health


def test_steady_training_without_markers_off_has_no_caution():
    label, recovery = label_of(computation(steady_history(), nights()))
    assert label["code"] == "maintaining"
    assert label["caution"] is False
    assert label["tone"] == "ok"
    assert recovery["unusual"] == []


def test_one_marker_off_calls_for_caution_and_turns_the_status_orange():
    label, recovery = label_of(computation(steady_history(), low_hrv_week(nights())))
    assert label["code"] == "maintaining"
    assert label["caution"] is True
    assert label["tone"] == "watch"
    assert "hrv_below_range" in label["reasons"]
    assert recovery["unusual"] == ["hrv"]


def test_caution_applies_to_a_light_week_too():
    runs = [a for a in steady_history() if (TODAY - a.day).days >= 7]
    label, _ = label_of(computation(runs, low_hrv_week(nights())))
    assert label["code"] == "recovery"
    assert label["caution"] is True
    assert label["tone"] == "watch"


def test_illness_keeps_its_own_advice_and_is_an_alert():
    health = nights()
    for h in health:
        if (TODAY - h.day).days < 2:
            h.resting_hr += 12
    label, recovery = label_of(computation(steady_history(), health))
    assert label["code"] == "possible_illness"
    assert label["caution"] is False
    assert label["tone"] == "alert"
    assert "resting_hr" in recovery["unusual"]


def test_short_history_has_the_same_fields():
    label, _ = label_of(computation(steady_history(days=20)))
    assert label["code"] == "insufficient_data"
    assert label["caution"] is False
    assert label["tone"] == "ok"


def test_recovery_summary_and_status_reasons_come_from_the_same_list():
    health = low_hrv_week(nights())
    for h in health:
        if (TODAY - h.day).days < 7:
            h.sleep_seconds -= 3600
            h.fatigue = 4
    label, recovery = label_of(computation(steady_history(), health))
    assert recovery["unusual"] == ["hrv", "fatigue", "sleep"]
    assert recovery["tracked"] == 4
    for reason in ("hrv_below_range", "fatigue_reported", "sleep_below_usual"):
        assert reason in label["reasons"]


def test_sleep_under_seven_hours_but_usual_is_not_a_marker_off():
    _, recovery = label_of(computation(steady_history(), nights(sleep=6.5)))
    assert recovery["sleep"]["short"] is True
    assert recovery["sleep"]["below_usual"] is False
    assert recovery["unusual"] == []


def test_training_summary_at_a_past_day_only_counts_runs_before_it():
    comp = computation(steady_history(every=1))
    now = comp.training_summary()
    past = comp.training_summary(day=TODAY - timedelta(days=30))
    assert now[0] == pytest.approx(past[0])
    early = comp.training_summary(day=comp.first_day + timedelta(days=6))
    assert early[0] == pytest.approx(now[0] / 8)
