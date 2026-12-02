"""The status is served with the figures it was decided on, taken from the day that gave it."""

from datetime import timedelta

import pytest

from modules.training_status import schema

from .helpers import TODAY, computation, label_of, nights, steady_history
from .test_contract import HEAD, sent

FIGURES = (
    "break_days",
    "break_last_day",
    "idle_days",
    "very_low",
    "resting_hr_nights",
    "resting_hr_limit",
    "hrv",
    "resting_hr",
    "sleep",
    "fatigue",
)


def served(comp) -> tuple[dict, list[str]]:
    """The status as the route sends it, with the raw codes of the replayed days for the messages."""
    label, _ = label_of(comp)
    out = sent(schema.TrainingStatus, {**HEAD, "status": label})["status"]
    series = comp.daily_series()
    codes = [comp.raw_status(series, [], TODAY - timedelta(days=k))["code"] for k in range(5, -1, -1)]
    return out, codes


def others(basis: dict, kept: set[str]) -> dict:
    return {key: basis[key] for key in FIGURES if key not in kept and basis.get(key) is not None}


def test_a_return_is_served_with_its_latest_break():
    """A twelve-day break five weeks ago, then a sixteen-day one that ended nine days ago."""
    idle = {*range(10, 26), *range(40, 52)}
    runs = [a for a in steady_history(every=1) if (TODAY - a.day).days not in idle]
    out, codes = served(computation(runs, nights()))
    assert out["code"] == "returning", codes
    basis = out["basis"]
    assert basis["break_days"] == 16
    assert basis["break_last_day"] == (TODAY - timedelta(days=10)).isoformat()
    assert others(basis, {"break_days", "break_last_day"}) == {}


def test_two_idle_weeks_are_served_without_a_very_low_load():
    runs = [a for a in steady_history(every=1) if (TODAY - a.day).days > 16]
    out, codes = served(computation(runs, nights()))
    assert out["code"] == "detraining", codes
    assert out["basis"]["idle_days"] == 16
    assert out["basis"].get("very_low") is None
    assert others(out["basis"], {"idle_days"}) == {}


def test_a_very_light_fortnight_is_served_without_idle_days():
    runs = steady_history(every=1)
    for a in runs:
        if (TODAY - a.day).days <= 24:
            a.minutes *= 0.1
            a.hr_seconds = {140: int(a.minutes * 60)}
    out, codes = served(computation(runs, nights()))
    assert out["code"] == "detraining", codes
    assert out["basis"]["very_low"] is True
    assert out["basis"].get("idle_days") is None
    assert others(out["basis"], {"very_low"}) == {}


def test_a_long_stop_is_served_with_both_causes():
    runs = [a for a in steady_history(every=1) if (TODAY - a.day).days > 30]
    out, codes = served(computation(runs, nights()))
    assert out["code"] == "detraining", codes
    assert out["basis"]["idle_days"] == 30
    assert out["basis"]["very_low"] is True


def held_illness(raised: tuple[int, ...] = ()):
    """Nights three and two days ago raised, and the `raised` ones; the alert ends this morning but still shows."""
    health = nights()
    for h in health:
        if (TODAY - h.day).days in (2, 3, *raised):
            h.resting_hr += 12
    return computation(steady_history(every=1), health)


def test_a_held_illness_alert_is_served_with_the_nights_of_its_day():
    comp = held_illness()
    out, codes = served(comp)
    assert out["code"] == "possible_illness", codes
    assert "status_held" in out["reasons"], codes
    basis = out["basis"]
    assert basis["day"] == (TODAY - timedelta(days=1)).isoformat()
    assert basis["resting_hr_nights"] == [61.0, 48.0]
    # The 28 usual nights of yesterday, 8 to 35 days ago: 9 at 47, 9 at 48, 10 at 49; spread under 1.5.
    assert basis["resting_hr_limit"] == pytest.approx((9 * 47 + 9 * 48 + 10 * 49) / 28 + 2 * 1.5, rel=1e-9)
    assert basis["resting_hr"]["acute"] is True
    assert comp.markers(TODAY)["resting_hr"]["acute"] is False
    assert others(basis, {"resting_hr_nights", "resting_hr_limit", "resting_hr"}) == {}


def test_the_limit_of_a_held_illness_alert_leaves_out_the_nights_of_an_earlier_one():
    """An earlier alert on the nights 21 and 20 days ago, over by the next two nights."""
    out, codes = served(held_illness(raised=(20, 21)))
    assert out["code"] == "possible_illness", codes
    assert out["basis"]["day"] == (TODAY - timedelta(days=1)).isoformat()
    # The 28 nights 8 to 35 days ago less the two raised ones, a 49 and a 47: 8 at 47, 9 at 48, 9 at 49.
    assert out["basis"]["resting_hr_limit"] == pytest.approx((8 * 47 + 9 * 48 + 9 * 49) / 26 + 2 * 1.5, rel=1e-9)


def test_a_held_strain_alert_is_served_with_the_markers_of_its_day():
    """A heavy fortnight and a tired day three days ago, a rating that has aged out of today's markers."""
    runs = steady_history(every=1)
    for a in runs:
        if 1 <= (TODAY - a.day).days <= 10:
            a.minutes *= 2
            a.hr_seconds = {140: int(a.minutes * 60)}
    health = nights()
    for h in health:
        if h.day == TODAY - timedelta(days=3):
            h.fatigue = 5
    comp = computation(runs, health)
    out, codes = served(comp)
    assert out["code"] == "strain_signals", codes
    assert "status_held" in out["reasons"], codes
    basis = out["basis"]
    assert basis["day"] == (TODAY - timedelta(days=1)).isoformat()
    assert basis["fatigue"] == {"recent": 5.0, "today": None, "days": 1, "high": True}
    assert comp.markers(TODAY)["fatigue"] is None
    for key in ("hrv", "resting_hr", "sleep"):
        assert basis[key]["nights"] == 7
    # Yesterday's week, nights 1 to 7 days ago; today's starts a night later and is lower.
    assert basis["resting_hr"]["recent"] == pytest.approx(48.0, rel=1e-9)
    assert basis["resting_hr"]["baseline"] == pytest.approx((9 * 47 + 9 * 48 + 10 * 49) / 28, rel=1e-9)
    assert basis["sleep"]["recent"] == pytest.approx(7.5 * 3600, rel=1e-9)
    assert comp.markers(TODAY)["resting_hr"]["recent"] != pytest.approx(48.0)
    assert comp.markers(TODAY)["sleep"]["recent"] != pytest.approx(7.5 * 3600)
    assert basis["hrv"]["recent"] != comp.markers(TODAY)["hrv"]["recent"]
    assert others(basis, {"hrv", "resting_hr", "sleep", "fatigue"}) == {}
