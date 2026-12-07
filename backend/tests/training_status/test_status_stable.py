"""The status only moves for good reasons: finished days, a holding time, progress that is real."""

from datetime import timedelta

import pytest

from modules.training_status import predict, status

from .helpers import HR_MAX, TODAY, activity, computation, label_of, nights, steady_history


def without_today(activities):
    return [a for a in activities if a.day < TODAY]


def levels_for(comp, gain: float, sd: float, evidence_age: int | None):
    """A level history rising by `gain` over the last six weeks."""
    first = comp.first_day.toordinal()
    evidence = None if evidence_age is None else TODAY.toordinal() - evidence_age
    out = []
    for i in range(comp.n_days):
        left = comp.n_days - 1 - i
        level = 1.4 + gain * (1 - min(left, 42) / 42)
        out.append(predict.DayLevel(first + i, level, sd, evidence))
    return out


def rising_history():
    """Steady training, half as much again for the last five weeks."""
    runs = steady_history(every=1)
    for a in runs:
        if (TODAY - a.day).days < 35:
            a.minutes *= 1.5
            a.hr_seconds = {140: int(a.minutes * 60)}
    return runs


def test_steady_training_reads_the_same_morning_and_evening():
    runs = steady_history(every=1)
    evening, _ = label_of(computation(runs, nights()))
    morning, _ = label_of(computation(without_today(runs), nights()))
    assert evening["code"] == morning["code"] == "maintaining"
    assert evening["short_ratio"] == pytest.approx(morning["short_ratio"])
    assert evening["short_ratio"] == pytest.approx(1.0)


def test_a_session_today_judges_nothing_before_midnight():
    runs = without_today(steady_history(every=1))
    big = activity(TODAY, 9999, minutes=300.0, bpm=170)
    morning, _ = label_of(computation(runs, nights()))
    evening, _ = label_of(computation([*runs, big], nights()))
    for key in ("code", "reasons", "short_ratio", "long_change", "confidence"):
        assert evening[key] == morning[key]


def test_week_tile_and_status_read_the_same_figure():
    comp = computation(rising_history(), nights())
    label, _ = label_of(comp)
    week, usual = comp.week_load(comp.daily_series()["daily"])
    assert label["short_ratio"] == pytest.approx(week / usual)


def test_a_one_day_jump_does_not_change_the_status():
    runs = without_today(steady_history(every=1))
    runs.append(activity(TODAY - timedelta(days=1), 9999, minutes=400.0, bpm=165))
    comp = computation(runs, nights())
    series = comp.daily_series()
    assert comp.raw_status(series, [], TODAY)["code"] == "building"
    label = comp.label(series, [])
    assert label["code"] == "maintaining"
    assert "status_held" in label["reasons"]
    assert label["basis"]["day"] < TODAY.isoformat()


@pytest.mark.parametrize(
    ("codes", "shown"),
    [
        (["maintaining"] * 5 + ["building"], "maintaining"),
        (["maintaining"] * 5 + ["building"] * 2, "maintaining"),
        (["maintaining"] * 5 + ["building"] * 3, "building"),
        (["maintaining"] * 5 + ["building", "recovery", "building", "recovery"], "maintaining"),
        (["maintaining"] * 5 + ["strain_signals"], "strain_signals"),
        (["maintaining"] * 5 + ["possible_illness"], "possible_illness"),
        (["maintaining", "possible_illness", "maintaining"], "possible_illness"),
        (["maintaining", "possible_illness", "maintaining", "building"], "building"),
        (["maintaining", "strain_signals", "building", "strain_signals", "building"], "strain_signals"),
        (["strain_signals", "possible_illness"], "possible_illness"),
        (["insufficient_data", "insufficient_data", "building"], "building"),
        (["building", "building", "insufficient_data"], "insufficient_data"),
    ],
)
def test_holding_time(codes, shown):
    assert status.held_status(codes) == shown


def test_acute_resting_heart_rate_changes_the_status_the_same_day():
    health = nights()
    for h in health:
        if (TODAY - h.day).days < 2:
            h.resting_hr += 12
    comp = computation(steady_history(every=1), health)
    series = comp.daily_series()
    assert comp.raw_status(series, [], TODAY - timedelta(days=2))["code"] == "maintaining"
    assert comp.label(series, [])["code"] == "possible_illness"


def test_progress_needs_a_recent_reference_and_a_gain_above_the_uncertainty():
    comp = computation(rising_history(), nights())
    series = comp.daily_series()
    proven = comp.label(series, levels_for(comp, gain=0.03, sd=0.01, evidence_age=10))
    assert proven["code"] == "productive"
    assert "performance_rising" in proven["reasons"]
    stale = comp.label(series, levels_for(comp, gain=0.03, sd=0.01, evidence_age=60))
    assert stale["code"] == "building"
    small = comp.label(series, levels_for(comp, gain=0.005, sd=0.02, evidence_age=10))
    assert small["code"] == "building"
    never = comp.label(series, levels_for(comp, gain=0.03, sd=0.01, evidence_age=None))
    assert never["code"] == "building"


@pytest.mark.parametrize(("idle", "code"), [(6, "recovery"), (13, "recovery"), (16, "detraining")])
def test_loss_of_form_needs_two_idle_weeks(idle, code):
    runs = [a for a in steady_history(every=1) if (TODAY - a.day).days > idle]
    label, _ = label_of(computation(runs, nights()))
    assert label["code"] == code


def test_a_declared_pause_is_not_a_loss_of_form():
    runs = [a for a in steady_history(every=1) if (TODAY - a.day).days > 16]
    comp = status.StatusComputation(
        runs, nights(), HR_MAX, "male", TODAY, paused=frozenset(TODAY - timedelta(days=i) for i in range(16))
    )
    comp.compute_loads()
    label, _ = label_of(comp)
    assert label["code"] == "paused"


@pytest.mark.parametrize("back", [1, 2, 4])
def test_the_mornings_after_a_declared_pause_are_a_return_not_a_loss_of_form(back):
    """Twenty days of pause, then running again every day since `back` days."""
    runs = [a for a in steady_history(every=1) if (TODAY - a.day).days > 20 + back or (TODAY - a.day).days < back]
    pause = frozenset(TODAY - timedelta(days=back + i) for i in range(20))
    comp = status.StatusComputation(runs, nights(), HR_MAX, "male", TODAY, paused=pause)
    comp.compute_loads()
    label, _ = label_of(comp)
    assert label["code"] in ("returning", "recovery"), label


def test_a_very_light_fortnight_is_a_loss_of_form_but_a_very_light_week_is_not():
    def history(light_days):
        runs = steady_history(every=1)
        for a in runs:
            if (TODAY - a.day).days <= light_days:
                a.minutes *= 0.1
                a.hr_seconds = {140: int(a.minutes * 60)}
        return runs

    week, _ = label_of(computation(history(8), nights()))
    assert week["code"] == "recovery"
    fortnight, _ = label_of(computation(history(24), nights()))
    assert fortnight["code"] == "detraining"


def test_reliable_data_needs_half_of_the_load_from_a_chest_strap():
    strap, _ = label_of(computation(steady_history(every=1), nights()))
    assert strap["confidence"] == "high"
    wrist, _ = label_of(computation(steady_history(every=1, hr_source="optical"), nights()))
    assert wrist["confidence"] == "medium"
    mixed = steady_history(every=1)
    for a in mixed:
        if a.activity_id % 3 == 0:
            a.hr_source = "optical"
    label, _ = label_of(computation(mixed, nights()))
    assert label["confidence"] == "high"


def with_runs_without_heart_rate():
    """Every fourth run has no heart rate, so its load is the usual one: a quarter of the last 28 days."""
    runs = steady_history(every=1)
    for a in runs:
        if a.activity_id % 4 == 0:
            a.hr_seconds = {}
    return runs


def resting_pulse_only():
    out = nights()
    for h in out:
        h.hrv = h.sleep_seconds = None
    return out


@pytest.mark.parametrize(
    ("runs", "health", "confidence", "strap_share", "estimated_share", "night_markers"),
    [
        (steady_history(every=1), nights(), "high", 1.0, 0.0, 3),
        (steady_history(every=1, hr_source="optical"), nights(), "medium", 0.0, 0.0, 3),
        (steady_history(every=1), (), "low", 1.0, 0.0, 0),
        (with_runs_without_heart_rate(), nights(days=300), "medium", 0.75, 0.25, 3),
        (steady_history(every=1), resting_pulse_only(), "medium", 1.0, 0.0, 1),
    ],
    ids=["strap", "wrist", "no nights", "estimated", "one marker"],
)
def test_confidence_is_served_with_the_measures_that_gave_it(
    runs, health, confidence, strap_share, estimated_share, night_markers
):
    label, _ = label_of(computation(runs, health))
    assert label["confidence"] == confidence
    assert label["confidence_measures"] == {
        "strap_share": pytest.approx(strap_share),
        "estimated_share": pytest.approx(estimated_share),
        "night_markers": night_markers,
    }


def test_no_share_is_served_without_load_over_the_last_28_days():
    runs = [a for a in steady_history(every=1) if (TODAY - a.day).days > 28]
    label, _ = label_of(computation(runs, nights()))
    assert label["code"] != "insufficient_data"
    assert label["confidence"] == "medium"
    assert label["confidence_measures"] == {"strap_share": None, "estimated_share": None, "night_markers": 3}


def test_no_confidence_measures_without_a_status():
    label, _ = label_of(computation(steady_history(days=5, every=1), nights()))
    assert label["code"] == "insufficient_data"
    assert "confidence_measures" not in label
