"""Recovery markers that only speak when something is really off."""

from datetime import timedelta

import pytest

from modules.training_status.engine import status

from .helpers import TODAY, activity, computation, label_of, nights, steady_history


def age(h) -> int:
    return (TODAY - h.day).days


def heavy_week():
    """Steady training, then a week well above the load threshold."""
    runs = steady_history(every=1)
    for a in runs:
        if 1 <= (TODAY - a.day).days <= 7:
            a.minutes *= 2
            a.hr_seconds = {140: int(a.minutes * 60)}
    return runs


def test_two_nights_out_of_seven_give_no_marker_and_no_error():
    health = [h for h in nights() if age(h) >= 7 or age(h) < 2]
    label, recovery = label_of(computation(steady_history(), health))
    assert recovery["hrv"] is None
    assert recovery["resting_hr"] is None
    assert recovery["sleep"] is None
    assert recovery["unusual"] == []
    assert label["code"] == "maintaining"
    assert label["confidence"] == "low"


def test_thirteen_base_nights_give_no_hrv_range():
    health = nights(days=20)
    for h in health:
        if age(h) < 7:
            h.hrv *= 0.5
    _, recovery = label_of(computation(steady_history(), health))
    assert recovery["hrv"]["low"] is None
    assert recovery["hrv"]["high"] is None
    assert recovery["hrv"]["below"] is False
    assert "hrv" not in recovery["unusual"]
    assert all(point["low"] is None for point in recovery["series"]["hrv"])


def test_a_high_hrv_alone_is_not_a_sign_of_fatigue():
    """Also what a sensor change reading 10 % higher looks like."""
    health = nights()
    for h in health:
        if age(h) < 7:
            h.hrv *= 1.10
    label, recovery = label_of(computation(steady_history(), health))
    assert recovery["hrv"]["above"] is True
    assert recovery["hrv"]["below"] is False
    assert recovery["unusual"] == []
    assert label["caution"] is False


def test_a_high_hrv_counts_next_to_another_marker():
    health = nights()
    for h in health:
        if age(h) < 7:
            h.hrv *= 1.10
            h.sleep_seconds -= 3600
    label, recovery = label_of(computation(steady_history(), health))
    assert recovery["unusual"] == ["hrv", "sleep"]
    assert label["reasons"][-2:] == ["hrv_above_range", "sleep_below_usual"]


def test_a_low_hrv_is_a_sign_of_fatigue():
    health = nights()
    for h in health:
        if age(h) < 7:
            h.hrv *= 0.85
    label, recovery = label_of(computation(steady_history(), health))
    assert recovery["hrv"]["below"] is True
    assert label["caution"] is True
    assert "hrv_below_range" in label["reasons"]


def test_the_hrv_range_of_the_chart_moves_with_time():
    health = nights(days=120)
    for h in health:
        if age(h) > 60:
            h.hrv *= 0.8
    _, recovery = label_of(computation(steady_history(), health))
    lows = [point["low"] for point in recovery["series"]["hrv"] if point["low"] is not None]
    assert lows[-1] > lows[0] * 1.1


def test_a_rating_of_four_today_calls_for_caution_whatever_the_days_before():
    health = nights()
    for h in health:
        if age(h) == 0:
            h.fatigue = 4
        elif age(h) < 3:
            h.fatigue = 2
    label, recovery = label_of(computation(steady_history(), health))
    assert recovery["fatigue"]["high"] is True
    assert recovery["unusual"] == ["fatigue"]
    assert label["code"] == "maintaining"
    assert label["caution"] is True


def test_an_old_high_rating_no_longer_counts():
    health = nights()
    for h in health:
        if age(h) == 4:
            h.fatigue = 5
    label, recovery = label_of(computation(steady_history(), health))
    assert recovery["fatigue"] is None
    assert label["caution"] is False


def test_a_high_rating_is_enough_for_strain_when_the_load_is_high():
    health = nights()
    health[0].fatigue = 4
    label, _ = label_of(computation(heavy_week(), health))
    assert label["short_ratio"] > status.LOAD_HIGH
    assert label["code"] == "strain_signals"
    assert label["reasons"] == ["load_above_usual", "fatigue_reported"]


def test_one_other_marker_is_not_enough_for_strain():
    health = nights()
    for h in health:
        if age(h) < 7:
            h.hrv *= 0.85
    label, _ = label_of(computation(heavy_week(), health))
    assert label["code"] != "strain_signals"
    assert label["caution"] is True


def test_sleep_counts_from_forty_five_minutes_under_the_usual_median():
    def recovery_with(deficit_minutes, holiday=False):
        health = nights()
        for h in health:
            if age(h) < 7:
                h.sleep_seconds -= deficit_minutes * 60
            elif holiday and 10 <= age(h) < 20:
                h.sleep_seconds += 2 * 3600
        return label_of(computation(steady_history(), health))[1]

    assert recovery_with(40)["sleep"]["below_usual"] is False
    assert recovery_with(50)["sleep"]["below_usual"] is True
    # Ten long nights out of twenty-eight hardly move the median.
    assert recovery_with(30, holiday=True)["sleep"]["below_usual"] is False


def illness_health(back_under: int):
    """Two nights of high resting heart rate, then `back_under` nights back to normal up to today."""
    health = nights()
    for h in health:
        if back_under <= age(h) < back_under + 2:
            h.resting_hr += 12
    return health


@pytest.mark.parametrize(("back_under", "raw"), [(0, True), (1, True), (2, False)])
def test_illness_alert_holds_until_two_nights_are_back_to_normal(back_under, raw):
    comp = computation(steady_history(every=1), illness_health(back_under))
    assert comp.markers(TODAY)["resting_hr"]["acute"] is raw


def test_nights_under_alert_are_left_out_of_the_usual_resting_heart_rate():
    health = illness_health(10)
    comp = computation(steady_history(every=1), health)
    clean = computation(steady_history(every=1), nights())
    assert comp.markers(TODAY)["resting_hr"]["baseline"] == pytest.approx(
        clean.resting_limit(TODAY, {TODAY - timedelta(days=10), TODAY - timedelta(days=11)})[0]
    )
    assert comp.markers(TODAY)["resting_hr"]["acute"] is False


def test_no_health_data_breaks_nothing():
    label, recovery = label_of(computation([*steady_history(), activity(TODAY, 9999)]))
    assert recovery["tracked"] == 0
    assert label["code"] == "maintaining"
