"""A stop, a reduced load and the return of training: what the level loses, keeps and gets back.

The figures are those of the cases the review was replayed on: 300 days at a constant load, then the case.
"""

import json
from datetime import timedelta

import numpy as np
import pytest

from modules.training_status import load, predict, service, status, suggest

from . import histories
from .helpers import TODAY, activity, nights
from .histories import END

GAMMA = 0.07
BASE = 300


def case(after: list[float], fast_every: int | None = 7) -> list[predict.DayLevel]:
    daily = np.array([100.0] * BASE + after)
    fast_days = np.zeros(len(daily), dtype=bool)
    if fast_every:
        fast_days[::fast_every] = True
    race = predict.Effort(200, [(3600.0, 4.0)], race=True, confirmed=True)
    return predict.run_filter([race], GAMMA, 0, len(daily) - 1, load.ewma(daily, 42), daily, fast_days=fast_days)


def lost(days: list[predict.DayLevel]) -> np.ndarray:
    """Share of the level lost on each day, in percent."""
    return 100 * np.array([d.declined for d in days])


def first_loss(days: list[predict.DayLevel]) -> int | None:
    steps = np.diff(lost(days), prepend=0.0)
    return int(np.argmax(steps > 0)) - BASE if (steps > 0).any() else None


def largest_daily_regain(days: list[predict.DayLevel]) -> float:
    return float(-np.diff(lost(days)).min())


STOPS = [(14, 1.48), (21, 3.16), (28, 4.56), (42, 6.67), (66, 8.81), (90, 9.89)]


@pytest.mark.parametrize(("stop", "expected"), STOPS)
def test_a_stop_costs_what_the_curve_of_the_review_says(stop, expected):
    days = case([0.0] * stop + [100.0] * 120)
    assert first_loss(days) == 9
    assert lost(days)[BASE + stop] == pytest.approx(expected, abs=0.05)


@pytest.mark.parametrize(("stop", "_"), STOPS)
def test_what_a_stop_cost_comes_back_and_no_day_gives_more_than_the_cap(stop, _):
    days = case([0.0] * stop + [100.0] * 120)
    assert largest_daily_regain(days) <= 100 * predict.REGAIN_CAP + 1e-9
    assert lost(days)[BASE + stop + 56] < lost(days)[BASE + stop] / 3


def test_after_three_weeks_off_two_thirds_come_back_in_a_fortnight():
    days = lost(case([0.0] * 21 + [100.0] * 120))
    assert days[BASE + 28] == pytest.approx(1.74, abs=0.05)
    assert days[BASE + 35] == pytest.approx(0.69, abs=0.05)
    assert days[BASE + 49] == pytest.approx(0.11, abs=0.05)
    assert days[BASE + 77] == 0


def test_a_return_under_half_the_load_gives_nothing_back():
    days = lost(case([0.0] * 21 + [30.0] * 120))
    assert (np.diff(days[BASE:]) >= 0).all()
    assert days[BASE + 77] == pytest.approx(3.98, abs=0.05)


def test_two_stops_a_jog_apart_add_up_into_one():
    days = lost(case([0.0] * 16 + [60.0] + [0.0] * 16 + [100.0] * 100))
    assert days[BASE + 16] == pytest.approx(2.08, abs=0.05)
    assert days[BASE + 33] == pytest.approx(4.72, abs=0.05)
    assert days[BASE + 40] == pytest.approx(3.30, abs=0.05)


def test_half_the_load_costs_nothing_while_a_fast_session_is_kept():
    days = case([50.0] * 119)
    assert first_loss(days) is None
    assert lost(days).max() == 0


def test_a_fast_session_every_twelve_days_is_still_kept():
    assert lost(case([50.0] * 119, fast_every=12)).max() == 0


def test_half_the_load_without_a_fast_session_costs_a_tenth_of_a_percent_a_week():
    days = case([50.0] * 120, fast_every=None)
    assert first_loss(days) == 8
    assert lost(days)[BASE + 28] == pytest.approx(0.30, abs=0.05)
    assert lost(days)[BASE + 70] == pytest.approx(0.90, abs=0.05)


def test_a_third_of_the_load_with_a_fast_session_costs_nothing_for_six_weeks():
    days = case([30.0] * 120)
    assert first_loss(days) == 41
    assert lost(days)[BASE + 70] == pytest.approx(0.43, abs=0.05)


def test_a_third_of_the_load_without_a_fast_session_costs_up_to_the_cap():
    days = lost(case([30.0] * 120, fast_every=None))
    assert days[BASE + 28] == pytest.approx(0.79, abs=0.05)
    assert days[BASE + 70] == pytest.approx(2.59, abs=0.05)
    assert days.max() == pytest.approx(100 * predict.REDUCED_CAP)


def test_a_taper_with_a_fast_session_costs_nothing():
    assert lost(case([50.0] * 14 + [100.0] * 60)).max() == 0


def test_a_taper_without_a_fast_session_costs_a_tenth_given_back_in_a_fortnight():
    days = lost(case([50.0] * 14 + [100.0] * 60, fast_every=None))
    assert days[BASE + 14] == pytest.approx(0.10, abs=0.05)
    assert days[BASE + 30] == 0


HISTORIES = {
    "stop": [0.0] * 42 + [100.0] * 120,
    "stop, back at 30 %": [0.0] * 21 + [30.0] * 120,
    "two stops": [0.0] * 16 + [60.0] + [0.0] * 16 + [100.0] * 100,
    "a third of the load": [30.0] * 150 + [100.0] * 60,
    "taper": [50.0] * 14 + [100.0] * 60,
}


@pytest.mark.parametrize("after", HISTORIES.values(), ids=HISTORIES.keys())
@pytest.mark.parametrize("fast_every", [7, None])
def test_without_an_effort_above_it_the_level_never_passes_where_it_stood_before_the_loss(after, fast_every):
    days = case(after, fast_every)
    assert max(d.level for d in days[BASE:]) <= days[BASE - 1].level + 1e-12


def test_a_race_in_the_middle_of_a_return_is_where_the_level_goes_and_stays():
    daily = [0.0] * 28 + [100.0] * 60
    returning = case(daily)
    day = BASE + 35
    assert returning[day].level < returning[day + 1].level
    # A race between the level of that day and the one before the stop: everything lost counts as shown.
    shown = (returning[day].level + returning[BASE - 1].level) / 2
    race = predict.Effort(day, [(3600.0, float(np.exp(shown)))], race=True, confirmed=True)
    fast_days = np.zeros(BASE + len(daily), dtype=bool)
    fast_days[::7] = True
    chronic, loads = load.ewma(np.array([100.0] * BASE + daily), 42), np.array([100.0] * BASE + daily)
    first = predict.Effort(200, [(3600.0, 4.0)], race=True, confirmed=True)
    days = predict.run_filter([first, race], GAMMA, 0, len(loads) - 1, chronic, loads, fast_days=fast_days)
    assert days[day].level == pytest.approx(shown)
    assert max(d.level for d in days[day:]) == pytest.approx(shown)
    # The race shows what was still lost: none of it is a loss under way any more.
    assert days[day - 1].declined > 0.02
    assert {d.declined for d in days[day:]} == {0.0}


def test_a_history_cut_on_a_day_gives_the_same_levels_up_to_that_day():
    daily = np.array([100.0] * BASE + [0.0] * 21 + [50.0] * 30 + [30.0] * 40 + [100.0] * 60)
    fast_days = np.zeros(len(daily), dtype=bool)
    fast_days[BASE + 60 :: 7] = True
    race = predict.Effort(200, [(3600.0, 4.0)], race=True, confirmed=True)
    declared = [predict.Declaration(BASE + 10, 3600.0, 3.9, predict.SIGMA_DECLARED_RACE)]
    chronic = load.ewma(daily, 42)
    for given in ([], declared):
        last = len(daily) - 1
        whole = predict.run_filter([race], GAMMA, 0, last, chronic, daily, declared=given, fast_days=fast_days)
        for end in (BASE + 15, BASE + 25, BASE + 55, BASE + 95, BASE + 110):
            n = end + 1
            cut = predict.run_filter(
                [race], GAMMA, 0, end, chronic[:n], daily[:n], declared=given, fast_days=fast_days[:n]
            )
            assert [(d.level, d.declined) for d in cut] == [(d.level, d.declined) for d in whole[:n]]


def test_a_declaration_that_places_the_level_forgets_what_was_lost_before_it():
    daily = np.array([100.0] * BASE + [0.0] * 21 + [100.0] * 120)
    fast_days = np.zeros(len(daily), dtype=bool)
    fast_days[::7] = True
    told = predict.Declaration(BASE + 15, 3600.0, 3.9, predict.SIGMA_DECLARED_RACE)
    days = predict.run_filter(
        [], GAMMA, 0, len(daily) - 1, load.ewma(daily, 42), daily, declared=[told], fast_days=fast_days
    )
    placed = days[told.day].level
    assert days[told.day - 1].declined > 0.01
    assert max(d.level for d in days[told.day :]) <= placed + 1e-12
    assert days[-1].level == pytest.approx(placed, abs=1e-9)


def test_a_value_given_in_a_stop_on_runs_alone_places_the_level_and_the_stop_goes_on_from_it():
    daily = np.array([100.0] * BASE + [0.0] * 40)
    fast_days = np.zeros(len(daily), dtype=bool)
    fast_days[:BASE:7] = True
    runs = [predict.Effort(day, [(3600.0, 3.5)]) for day in range(0, BASE, 3)]
    told = predict.Declaration(BASE + 20, 3600.0, 3.6, predict.SIGMA_DECLARED_RACE)
    days = predict.run_filter(
        runs, GAMMA, 0, len(daily) - 1, load.ewma(daily, 42), daily, declared=[told], fast_days=fast_days
    )
    placed = predict.implied_level(3.6, 3600.0, GAMMA)

    assert days[told.day - 1].declined > 0
    assert not any(d.anchored for d in days[: told.day])
    assert days[told.day].level == pytest.approx(placed, abs=1e-9)
    assert days[-1].level < placed - 0.01


def verdict_after(after: list[float], efforts: list[predict.Effort], last: int) -> str:
    daily = np.array([100.0] * BASE + after)[: last + 1]
    fast_days = np.zeros(len(daily), dtype=bool)
    fast_days[::7] = True
    days = predict.run_filter(efforts, GAMMA, 0, last, load.ewma(daily, 42), daily, fast_days=fast_days)
    return status.level_verdict(days)["code"]


def race_at(day: int, share: float) -> predict.Effort:
    """A confirmed one-hour race `share` above the level the races before the stop showed."""
    return predict.Effort(day, [(3600.0, 4.0 * float(np.exp(share)))], race=True, confirmed=True)


def test_a_race_in_the_hollow_of_a_stop_is_no_rise():
    # six weeks off cost 6.7 %; the race on the last day of it shows the level 3.3 % under where it was
    after = [0.0] * 42 + [100.0] * 60
    assert verdict_after(after, [race_at(BASE - 1, 0.0), race_at(BASE + 41, -0.033)], BASE + 41) == "stable"


def test_a_return_alone_is_neither_a_rise_nor_a_fall():
    after = [0.0] * 21 + [100.0] * 60
    assert verdict_after(after, [race_at(BASE - 1, 0.0)], BASE + 36) == "stable"


def test_a_race_above_the_level_before_the_stop_is_a_rise():
    after = [0.0] * 42 + [100.0] * 60
    assert verdict_after(after, [race_at(BASE - 1, 0.0), race_at(BASE + 41, 0.04)], BASE + 41) == "rising"


def test_a_projected_level_lowered_by_a_stop_is_no_rise():
    """Never anchored: the level told is the projection of the easy runs, which falls with what the stop takes."""

    def jog(day: int) -> predict.Effort:
        return predict.Effort(day, [(2700.0, 3.2)], gap={2700.0: 0.213}, run_speed=3.2)

    # Not all out, 20 minutes just under what the runs project: the level the filter holds comes close to it.
    speed = float(np.exp(predict.implied_level(3.2, 2700.0, GAMMA) + 0.34)) * predict.endurance_ratio(1200.0, GAMMA)
    session = predict.Effort(BASE - 8, [(1200.0, speed)])
    efforts = [jog(k) for k in range(BASE - 120, BASE, 2)] + [session]
    daily = np.array([0.0] * (BASE - 120) + [100.0] * 120 + [0.0] * 40)
    days = predict.run_filter(efforts, GAMMA, 0, len(daily) - 1, load.ewma(daily, 42), daily)
    for k in (21, 28, 33):
        shown = days[: BASE + k + 1]
        assert shown[-1].projected and shown[-1].declined > 0.03
        eve = days[BASE - 1]
        assert shown[-1].level == pytest.approx(eve.level - (shown[-1].declined - eve.declined), abs=1e-9)
        assert status.level_verdict(shown)["code"] == "stable"


def test_the_reference_kept_by_a_declared_history_reads_the_fast_sessions_too():
    """The reference is drawn from the history without the declaration: it keeps its fast sessions."""
    daily = np.array([100.0] * 201 + [50.0] * 150)
    fast_days = np.zeros(len(daily), dtype=bool)
    fast_days[::7] = True
    race = predict.Effort(200, [(3600.0, 4.0)], race=True, confirmed=True)
    # 20 minutes, not all out, 0.3 % under the level the race showed: the level, never lowered, stays above it.
    near = predict.Effort(340, [(1200.0, 4.0 * float(np.exp(-0.003)) * predict.endurance_ratio(1200.0, GAMMA))])
    declared = [predict.Declaration(250, 3600.0, 4.0, predict.SIGMA_DECLARED_RACE)]
    days = predict.run_filter(
        [race, near], GAMMA, 0, len(daily) - 1, load.ewma(daily, 42), daily, declared=declared, fast_days=fast_days
    )
    assert days[-1].declined == 0
    assert days[-1].evidence_day == 200


def day_level(day: int, level: float, declined: float) -> predict.DayLevel:
    return predict.DayLevel(day, level, 0.01, evidence_day=40, sd_slow=0.01, declined=declined)


def test_a_level_coming_back_after_a_stop_is_no_rise():
    back = [day_level(k, 1.30 + 0.03 * k / 42, 0.03 - 0.03 * k / 42) for k in range(43)]
    assert status.level_verdict(back)["code"] == "stable"


def test_a_race_above_the_level_is_still_a_rise_after_a_loss():
    faster = [day_level(k, 1.30, 0.03) for k in range(42)] + [day_level(42, 1.36, 0.0)]
    assert status.level_verdict(faster)["code"] == "rising"
    steady = [day_level(k, 1.30, 0.0) for k in range(42)] + [day_level(42, 1.33, 0.0)]
    assert status.level_verdict(steady)["code"] == "rising"


def test_a_race_run_in_a_hollow_made_up_since_bounds_the_time_as_run():
    now = predict.DayLevel(60, 1.33, 0.01, declined=0.0, aged=0.002)
    in_hollow = predict.DayLevel(30, 1.30, 0.01, declined=0.03, aged=0.001)
    level_ground = predict.DayLevel(30, 1.30, 0.01, declined=0.0, aged=0.001)
    assert predict.proven_time(1000.0, in_hollow, now) == predict.proven_time(1000.0, level_ground, now)


def drifting(easy_hr: float | None, resting_after: float) -> status.StatusComputation:
    """A tempo a month ago, then nights whose resting heart rate is `resting_after`."""
    run = TODAY - timedelta(days=30)
    runs = [activity(run - timedelta(days=20), 1, bpm=130), activity(run, 2, minutes=60, bpm=155)]
    health = nights(60, today=run, resting=50.0) + nights(30, today=TODAY, resting=resting_after)
    comp = status.StatusComputation(runs, health, 190.0, "male", TODAY, easy_hr=easy_hr)
    comp.compute_loads()
    return comp


@pytest.mark.parametrize(("easy_hr", "after"), [(None, 70.0), (174.0, 72.0)])
def test_a_resting_heart_rate_that_moves_later_changes_no_past_fast_day(easy_hr, after):
    steady, moved = drifting(easy_hr, 50.0), drifting(easy_hr, after)
    run = steady.index(TODAY - timedelta(days=30))
    # Today's first threshold crosses the heart rate of the tempo: read today, the day would change.
    assert steady.thresholds(None)["lt1_hr"] < 155 < moved.thresholds(None)["lt1_hr"]
    flags = suggest.fast_days(steady)
    assert flags[run] and not flags[run - 20]
    assert np.array_equal(suggest.fast_days(moved), flags)


def body(activities, day) -> dict:
    out, _, _ = service.compute_status(
        histories.until(activities, day), histories.health(day), 190.0, "profile", "male", day
    )
    json.dumps(out, allow_nan=False)
    return out


def test_the_status_reads_the_tempos_as_sessions_that_keep_the_level():
    switch = END - timedelta(days=70)
    before = [a for a in histories.constant(race_days_ago=100) if a.day <= switch]
    after = [switch + timedelta(days=k) for k in range(4, 71, 4)]
    kept = [(histories.tempo if n % 2 else histories.easy_run)(d, 7000 + n) for n, d in enumerate(after)]
    dropped = [histories.easy_run(d, 7000 + n) for n, d in enumerate(after)]

    def pace(activities, day):
        return body(activities, day)["fitness"]["thresholds"]["60"]["pace"]

    assert pace(before + kept, END) == pace(before + kept, switch)
    assert pace(before + dropped, END) > pace(before + dropped, switch) * 1.003
