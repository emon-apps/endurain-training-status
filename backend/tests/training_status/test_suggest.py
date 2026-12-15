"""What the day's suggestion says in the situations it was written for."""

from dataclasses import fields, replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from modules.training_status import suggest
from modules.training_status.suggest import Day, View

from .helpers import activity

MONDAY = date(2026, 11, 30)
EASY = {0: 35.0, 2: 45.0, 3: 30.0}  # weekday: minutes
SESSIONS = (1, 4)
LONG_KM = 15.0


def routine(until: date, weeks: int = 30, long_km: float = LONG_KM) -> dict[date, Day]:
    """
    Weeks of the same training: easy runs, sessions on Tuesday and Friday, a long run on Sunday. One week in
    four has shorter easy runs, the last one before `until` among them.
    """
    days = {}
    for i in range(1, 7 * weeks + 1):
        d = until - timedelta(days=i)
        weekday = d.weekday()
        if weekday in EASY:
            minutes = EASY[weekday] * (0.5 if ((until - d).days - 1) // 7 % 4 == 0 else 1.0)
            days[d] = Day(d, minutes * 1.3, 0.0, 0.0, minutes, minutes * 1.3, minutes / 5.5, minutes / 5.5, minutes)
        elif weekday in SESSIONS:
            days[d] = Day(d, 100.0, 80.0, 0.0, 50.0, 100.0, 10.0, 10.0, 50.0)
        elif weekday == 6:
            days[d] = outing(d, long_km)
    return days


def outing(d: date, km: float) -> Day:
    """An easy run of `km` kilometres, the day's only one."""
    return Day(d, 100.0, 0.0, 0.0, km * 5.2, 100.0, km, km, km * 5.2)


def sundays(days: dict[date, Day], *km: float | Day | None) -> dict[date, Day]:
    """The last Sundays before `MONDAY`, oldest first: a run of that length, the day given, or no run."""
    for i, x in enumerate(reversed(km)):
        d = MONDAY - timedelta(days=1 + 7 * i)
        if x is None:
            days.pop(d, None)
        else:
            days[d] = x if isinstance(x, Day) else outing(d, x)
    return days


def recent(days: dict[date, Day]) -> float:
    return suggest.long_run(view(MONDAY, days), MONDAY)[1]


def view(today: date, days: dict[date, Day] | None = None, **more) -> View:
    days = routine(today) if days is None else {d: x for d, x in days.items() if d < today}
    return View(today, days, more.pop("signals", []), pace_60=232.0, pace_vo2max=(214.0, 205.0), **more)


def kinds(v: View) -> dict[int, str]:
    plan, _ = suggest.plan(v)
    return {d.weekday(): s.kind for d, s in plan.items()}


@pytest.mark.parametrize(
    ("day", "inside"),
    [
        (date(2026, 11, 24), False),
        (date(2026, 11, 25), True),
        (date(2026, 11, 29), True),
        (date(2026, 11, 30), False),
    ],
)
def test_the_days_of_this_week_left_run_from_today_to_sunday(day, inside):
    assert suggest.today_to_sunday(day, date(2026, 11, 25)) is inside


def test_a_usual_week_holds_two_sessions_and_a_long_run():
    plan, week = suggest.plan(view(MONDAY))
    by_weekday = {d.weekday(): s for d, s in plan.items()}
    assert [s.kind for s in by_weekday.values()] == ["easy", "quality", "easy", "easy", "quality", "easy", "long"]
    assert by_weekday[4].session["main"] and not by_weekday[1].session["main"]
    assert by_weekday[5].optional, "Saturday is rarely run: an easy run is offered, rest would do"
    assert week["mode"] == "normal"


def test_no_session_on_the_day_after_one():
    days = routine(MONDAY + timedelta(days=7))
    wednesday = MONDAY + timedelta(days=2)
    plan, _ = suggest.plan(view(wednesday, days))
    assert plan[wednesday].kind == "easy"
    assert plan[wednesday].reasons[0]["code"] == "after_recover"
    assert [d.weekday() for d, s in plan.items() if s.kind == "quality"] == [4]


def test_a_session_not_run_moves_to_the_next_day_then_is_dropped():
    days = routine(MONDAY + timedelta(days=7))
    for weekday in (1, 2):
        days.pop(MONDAY + timedelta(days=weekday))
    assert kinds(view(MONDAY + timedelta(days=2), days))[2] == "quality"
    thursday = kinds(view(MONDAY + timedelta(days=3), days))
    assert [w for w, kind in thursday.items() if kind == "quality"] == [4], "one session is left, not two in a row"


def test_short_fast_repetitions_count_as_a_session_and_strides_do_not():
    assert Day(MONDAY, load=82.0, high=18.0, fast=303.0).hard
    assert not Day(MONDAY, load=60.0, high=5.0, fast=120.0).hard


def test_a_big_day_is_followed_by_short_easy_days_and_is_not_a_long_run_to_build_on():
    days = routine(MONDAY)
    race = MONDAY - timedelta(days=1)
    days[race] = Day(race, 204.0, 202.0, 1200.0, 67.0, 204.0, 17.0, 17.0)
    assert days[race].recover == 3
    plan, _ = suggest.plan(view(MONDAY, days))
    owed = [plan[MONDAY + timedelta(days=i)] for i in range(3)]
    assert all(s.kind == "easy" and s.minutes <= suggest.GAP_EASY_MINUTES for s in owed)
    assert owed[0].reasons[0]["code"] == "after_big"
    sunday = plan[MONDAY + timedelta(days=6)]
    assert sunday.kind == "long"
    assert sunday.distance_km < 17.0, "the long run builds on the long runs before, not on the race"


def test_the_long_run_after_a_very_big_day_is_halved_or_left_out():
    days = routine(MONDAY)
    race = MONDAY - timedelta(days=1)
    days[race] = Day(race, 440.0, 432.0, 0.0, 171.0, 440.0, 42.4, 42.4)
    plan, week = suggest.plan(view(MONDAY, days))
    assert all(plan[MONDAY + timedelta(days=i)].minutes <= suggest.GAP_EASY_MINUTES for i in range(6))
    assert week["long_km"] < 0.6 * LONG_KM
    assert plan[MONDAY + timedelta(days=6)].kind == "easy", "too short to be called a long run"


def test_a_week_without_a_long_run_does_not_lower_the_base():
    assert recent(sundays(routine(MONDAY), LONG_KM, None, LONG_KM)) == pytest.approx(LONG_KM)


def test_the_week_of_a_race_as_long_as_the_long_runs_is_left_out_whole():
    race = MONDAY - timedelta(days=1)
    days = sundays(routine(MONDAY), 16.0, 21.0, 18.0, Day(race, 204.0, 202.0, 1200.0, 67.0, 204.0, 16.9, 16.9))
    assert days[race].recover == 3
    assert recent(days) == pytest.approx((16.0 + 21.0 + 18.0) / 3), "neither the race nor the runs of its week"


def test_the_base_does_not_start_from_the_long_runs_that_led_to_a_much_longer_big_day():
    race = MONDAY - timedelta(days=15)
    marathon = Day(race, 440.0, 432.0, 0.0, 171.0, 440.0, 42.2, 42.2)
    assert marathon.recover > 1
    assert recent(sundays(routine(MONDAY), 25.0, 30.0, 34.0, marathon, LONG_KM, LONG_KM)) == pytest.approx(LONG_KM)


def test_a_run_short_of_the_floor_of_a_long_run_is_never_one_and_a_run_just_past_it_is():
    floor = suggest.LONG_MIN * suggest.rates(view(MONDAY), MONDAY)[2]
    for km in (floor - 0.1, floor + 0.1):
        days = sundays(routine(MONDAY), km, LONG_KM)
        assert suggest.LONG_MIN * suggest.rates(view(MONDAY, days), MONDAY)[2] == pytest.approx(floor)
        assert km > 10.0, "longer than the sessions: the week's longest run"
        if km < floor:
            assert recent(days) == pytest.approx(LONG_KM)
        else:
            assert recent(days) == pytest.approx((2 * LONG_KM + km) / 3)


def test_without_any_long_run_in_six_weeks_the_base_is_what_it_was():
    days = {d: x for d, x in routine(MONDAY).items() if d.weekday() != 6}
    race = MONDAY - timedelta(days=9)
    days[race] = Day(race, 220.0, 210.0, 0.0, 100.0, 220.0, 21.1, 21.1)
    assert days[race].recover > 1
    assert recent(days) == pytest.approx(10.0), "the longest outings of the weeks, the race left out"


def test_only_the_last_three_long_runs_count():
    assert recent(sundays(routine(MONDAY), 25.0, LONG_KM, LONG_KM, LONG_KM, None)) == pytest.approx(LONG_KM)


@pytest.mark.parametrize(("weeks", "factor"), [(0, 1.00), (1, 1.04), (2, 1.08)])
def test_the_long_run_rises_over_the_first_three_weeks_of_the_block(weeks, factor):
    start = MONDAY + timedelta(weeks=weeks)
    assert suggest.block(start)[1] == weeks
    v = view(start, routine(start))
    km, base, cap = suggest.long_run(v, start)
    assert base == pytest.approx(LONG_KM)
    assert cap > 1.08 * LONG_KM, "no bound at play"
    assert km == pytest.approx(factor * LONG_KM)


def test_a_fourth_week_long_run_shorter_than_the_base_before_it_is_left_out():
    assert suggest.block(MONDAY - timedelta(weeks=1))[1] == suggest.BLOCK_WEEKS - 1
    assert recent(sundays(routine(MONDAY), 20.0, 14.0, 16.0, 15.0, 14.9)) == pytest.approx(15.0)
    assert recent(sundays(routine(MONDAY), 20.0, 14.0, 16.0, 15.0, 15.0)) == pytest.approx((16.0 + 15.0 + 15.0) / 3)
    assert recent(sundays(routine(MONDAY), 20.0, 14.0, 16.0, 15.0, 17.0)) == pytest.approx((16.0 + 15.0 + 17.0) / 3)


def test_a_fourth_week_long_run_with_none_kept_before_it_only_needs_the_floor():
    days = {d: x for d, x in routine(MONDAY).items() if d.weekday() != 6}
    days = sundays(days, 13.0)
    assert suggest.LONG_MIN * suggest.rates(view(MONDAY, days), MONDAY)[2] > 10.0, "the sessions are not long runs"
    assert recent(days) == pytest.approx(13.0)


def test_a_short_long_run_of_another_week_of_the_block_still_lowers_the_base():
    assert suggest.block(MONDAY - timedelta(weeks=2))[1] == 2
    assert recent(sundays(routine(MONDAY), 13.0, LONG_KM)) == pytest.approx((LONG_KM + 13.0 + LONG_KM) / 3)


def test_a_big_day_in_a_fourth_week_breaks_the_base_as_any_other():
    race = MONDAY - timedelta(days=29)
    assert suggest.block(suggest.monday(race))[1] == suggest.BLOCK_WEEKS - 1
    marathon = Day(race, 440.0, 432.0, 0.0, 171.0, 440.0, 42.2, 42.2)
    days = sundays(routine(MONDAY), 34.0, marathon, None, None, LONG_KM, LONG_KM)
    assert suggest.LONG_MIN * suggest.rates(view(MONDAY, days), MONDAY)[2] > 10.0, "the sessions are not long runs"
    assert recent(days) == pytest.approx(LONG_KM)


def test_days_without_running_bring_a_gentle_return():
    days = {d: x for d, x in routine(MONDAY).items() if (MONDAY - d).days > 8}
    plan, week = suggest.plan(view(MONDAY, days))
    assert week["mode"] == "restart"
    first = [plan[MONDAY + timedelta(days=i)] for i in range(3)]
    assert all(s.kind == "easy" and s.minutes <= suggest.GAP_EASY_MINUTES for s in first)
    assert first[0].reasons[0] == {"code": "restart", "days_off": 9}


def test_a_sign_puts_the_session_off_and_so_does_the_morning_after_a_bad_night():
    tuesday = MONDAY + timedelta(days=1)
    days = routine(MONDAY + timedelta(days=7))
    days.pop(tuesday)
    off = suggest.plan(view(tuesday, days, signals=["hrv_below"]))[0][tuesday]
    assert off.kind == "easy" and off.reasons[0]["code"] == "signals"
    after = suggest.plan(view(tuesday, days, held=["unusual_night"]))[0][tuesday]
    assert after.kind == "easy" and after.reasons[0]["code"] == "day_after_signals"
    assert suggest.plan(view(tuesday, days))[0][tuesday].kind == "quality"


def test_a_likely_illness_asks_for_rest():
    plan, _ = suggest.plan(view(MONDAY, signals=["resting_hr_elevated", "possible_illness"]))
    assert plan[MONDAY].kind == "rest"


def test_a_week_starting_with_a_sign_is_lighter():
    _, usual = suggest.plan(view(MONDAY))
    _, light = suggest.plan(view(MONDAY, monday_signals=["sleep_below_usual"]))
    assert light["mode"] == "light"
    assert light["target"] < 0.85 * usual["target"]


def test_a_marker_on_for_days_stops_counting_but_a_night_sign_does_not():
    stuck = [["sleep_below_usual"]] * (suggest.STALE_DAYS + 1)
    assert suggest.fresh_signals(stuck) == []
    assert suggest.fresh_signals([[], *stuck[1:]]) == ["sleep_below_usual"]
    nights = [["unusual_night"]] * (suggest.STALE_DAYS + 1)
    assert suggest.fresh_signals(nights) == ["unusual_night"]


def test_a_declared_pause_suggests_nothing():
    plan, week = suggest.plan(view(MONDAY, paused=frozenset({MONDAY})))
    assert {s.kind for s in plan.values()} == {"pause"}
    assert "target" not in week


def test_the_long_run_never_jumps_past_the_longest_of_the_month():
    start = MONDAY + timedelta(weeks=2)
    assert suggest.block(start)[1] == 2, "the week the long run rises the most"
    days = routine(start)
    plan, week = suggest.plan(view(start, days))
    assert LONG_KM < week["long_km"] <= suggest.LONG_STEP * LONG_KM
    assert plan[start + timedelta(days=6)].kind == "long"
    for d in list(days):
        if d.weekday() == 6:
            days.pop(d)
    plan, _ = suggest.plan(view(start, days))
    assert plan[start + timedelta(days=6)].kind == "easy", "no long run lately: none is invented"


def test_the_blocks_follow_the_calendar_before_and_after_the_start():
    assert suggest.block(suggest.CYCLE_START) == ("threshold", 0)
    assert suggest.block(suggest.CYCLE_START + timedelta(weeks=4)) == ("vo2max", 0)
    assert suggest.block(suggest.CYCLE_START - timedelta(weeks=1)) == ("hills", 3)


def test_only_the_first_outing_of_a_day_sets_the_usual_slot():
    def outing(hour: int, minutes: float):
        return SimpleNamespace(
            activity_id=hour,
            day=MONDAY,
            start=datetime(2026, 11, 30, hour),
            sport="running",
            minutes=minutes,
            distance=minutes * 180.0,
            speed_score=1.0,
            repetition_seconds=0.0,
            rpe=None,
            race=False,
        )

    runs = [outing(19, 50.0), outing(12, 35.0)]
    parts = {a.activity_id: {"load": a.minutes, "high": 0.0, "fast_seconds": 0.0} for a in runs}
    day = suggest.gather(runs, parts, MONDAY + timedelta(days=1))[MONDAY]
    assert day.run_minutes == 35.0
    assert day.load == 85.0


def test_repetition_paces_go_from_the_long_model_to_the_reserve_above_it():
    slow, fast = suggest.vo2max_paces(224.0, 0.0465)
    assert fast < slow < 224.0


def test_a_pause_not_ended_by_hand_ends_on_the_eve_of_the_next_run():
    later = MONDAY + timedelta(days=10)
    # A run on the day of the declaration, then nothing for three days.
    runs = {MONDAY, MONDAY + timedelta(days=4)}
    assert suggest.paused_days([(MONDAY, None)], runs, later) == {MONDAY + timedelta(days=i) for i in range(4)}
    assert suggest.paused_days([(MONDAY, None)], {MONDAY}, MONDAY + timedelta(days=2)) == {
        MONDAY + timedelta(days=i) for i in range(3)
    }
    ended = suggest.paused_days([(MONDAY, MONDAY + timedelta(days=1))], set(), later)
    assert ended == {MONDAY, MONDAY + timedelta(days=1)}


def test_each_day_ahead_has_a_distance_at_the_pace_of_the_athletes_easy_runs():
    plan, week = suggest.plan(view(MONDAY))
    for s in plan.values():
        if s.kind == "easy":
            assert s.km == pytest.approx(s.minutes / 5.5)
        elif s.kind == "long":
            assert s.km == s.distance_km
        elif s.session["type"] == "hills":
            assert s.km == pytest.approx(s.minutes / 5.5), "a climb has no pace: counted at the easy one"
        else:
            assert s.minutes / 5.5 < s.km < s.minutes / 3.6, "repetitions are run faster than the easy pace"
    flat = suggest.plan(view(MONDAY - timedelta(days=21)))[0]
    session = next(s for s in flat.values() if s.kind == "quality")
    assert session.session["type"] != "hills" and session.km > session.minutes / 5.5
    counted = sum(s.km for s in plan.values() if not s.optional)
    assert week["projected_km"] == pytest.approx(counted)


def at_pace(days: dict[date, Day], seconds_per_km: float, sundays_too: bool = True) -> dict[date, Day]:
    """The same days, each run's distance its minutes at that pace."""
    return {
        d: x
        if d.weekday() == 6 and not sundays_too
        else replace(x, run_km=x.all_minutes * 60 / seconds_per_km, longest_km=x.all_minutes * 60 / seconds_per_km)
        for d, x in days.items()
    }


def test_the_long_run_lasts_its_kilometres_at_the_runner_s_easy_pace():
    monday_ = NO_FORM[0]
    v = view(monday_, at_pace(routine(monday_), 390.0))
    assert suggest.easy_pace(v, monday_) == pytest.approx(390.0)
    sunday, _ = long_day(v)
    assert sunday.session is None
    assert sunday.minutes == pytest.approx(sunday.distance_km * 6.5)


def test_without_an_easy_run_the_easy_pace_is_that_of_every_run():
    monday_ = NO_FORM[0]
    hard = {d: replace(x, fast=suggest.SESSION_FAST_S) for d, x in at_pace(routine(monday_), 390.0).items()}
    v = view(monday_, hard)
    assert suggest.usual_easy_pace(v.days, monday_) is None
    assert suggest.easy_pace(v, monday_) == pytest.approx(390.0)
    plan, _ = suggest.plan(v)
    runs = [s for s in plan.values() if s.kind == "easy" and not s.optional]
    assert runs and all(s.km == pytest.approx(s.minutes / 6.5) for s in runs)
    assert suggest.easy_pace(replace(v, endurance=(400.0, 380.0)), monday_) == pytest.approx(390.0)


def test_without_a_recent_run_the_easy_pace_is_the_fast_end_of_the_endurance_pace_then_the_long_run_pace():
    comp = SimpleNamespace(markers=lambda d: QUIET, resting={}, hrv_values={})
    activities, parts = outings((1, MONDAY - timedelta(days=60), "running", 45.0))

    def easy(endurance: tuple[float, float] | None) -> float:
        out, _ = suggest.build(
            comp, activities, parts, None, None, 0.06, MONDAY, level_known=False, endurance=endurance
        )
        return out["paces"]["easy"]

    assert easy((330.0, 300.0)) == 300.0
    assert easy(None) == suggest.LONG_PACE * 60


def test_a_slower_runner_s_long_run_leaves_less_to_the_easy_runs_and_the_week_stays_on_its_target():
    monday_ = NO_FORM[0]

    def week_at(seconds_per_km: float) -> tuple[suggest.Suggestion, float, dict]:
        plan, week = suggest.plan(view(monday_, at_pace(routine(monday_), seconds_per_km, sundays_too=False)))
        easy = sum(s.minutes for s in plan.values() if s.kind == "easy" and not s.optional)
        return plan[monday_ + timedelta(days=6)], easy, week

    fast_long, fast_easy, fast_week = week_at(306.0)
    slow_long, slow_easy, slow_week = week_at(360.0)
    assert slow_long.distance_km == fast_long.distance_km
    assert slow_long.minutes == pytest.approx(slow_long.distance_km * 6.0)
    assert slow_easy < fast_easy
    for week in (fast_week, slow_week):
        assert week["projected"] == pytest.approx(week["target"])


def test_every_session_has_a_ten_minute_cool_down_and_a_warm_up_at_least_as_long():
    v = view(MONDAY)
    for name, (by_week, _upkeep, _lighter) in suggest.SESSIONS.items():
        for week in range(len(by_week)):
            for main, light in ((True, False), (False, False), (False, True)):
                s = suggest.session(name, week, main, light, v)
                work = s["reps"] * s["rep_seconds"] + (s["reps"] - 1) * s["recovery_seconds"]
                assert s["cooldown_seconds"] == 600
                assert s["warmup_seconds"] >= 600
                assert s["warmup_seconds"] + work + s["cooldown_seconds"] == s["seconds"]
                assert s["seconds"] >= 45 * 60


def test_a_session_fills_the_usual_slot_and_grows_when_the_work_does_not_fit():
    v = view(MONDAY)
    short = suggest.session("vo2max", 3, True, False, v, slot_minutes=30.0)
    assert short["seconds"] == 45 * 60 and short["warmup_seconds"] == 45 * 60 - 990 - 600
    long_slot = suggest.session("vo2max", 3, True, False, v, slot_minutes=60.0)
    assert long_slot["seconds"] == 60 * 60
    big = suggest.session("threshold", 1, True, False, v, slot_minutes=30.0)
    assert big["seconds"] == 3 * 600 + 2 * 120 + 1200


def test_the_way_down_a_hill_takes_as_long_as_the_climb():
    s = suggest.session("hills", 0, True, False, view(MONDAY))
    assert s["recovery_seconds"] == s["rep_seconds"]


def test_the_week_lists_each_day_already_behind():
    thursday = MONDAY + timedelta(days=3)
    days = routine(MONDAY) | {
        MONDAY: Day(MONDAY, 50.0, 0.0, 0.0, 35.0, 50.0, 7.0, 7.0, 35.0),
        MONDAY + timedelta(days=1): Day(MONDAY + timedelta(days=1), 100.0, 80.0, 0.0, 30.0, 100.0, 9.0, 6.0, 45.0),
    }
    v = view(thursday, days)
    behind = suggest.done_days(v)
    assert [d["day"] for d in behind] == [(MONDAY + timedelta(days=i)).isoformat() for i in range(3)]
    assert behind[0] == {
        "day": MONDAY.isoformat(),
        "load": 50,
        "minutes": 35,
        "km": 7.0,
        "hard": False,
        "activity_id": None,
    }
    assert behind[1]["hard"] and behind[1]["minutes"] == 45 and behind[1]["km"] == 9.0
    assert behind[2] == {
        "day": (MONDAY + timedelta(days=2)).isoformat(),
        "load": 0,
        "minutes": 0,
        "km": 0.0,
        "hard": False,
        "activity_id": None,
    }
    _, week = suggest.plan(v)
    assert sum(d["load"] for d in behind) == round(week["done"])


def test_today_is_done_once_a_run_is_recorded():
    today = suggest.Suggestion(MONDAY, "quality", 45.0, 120.0)
    ran = Day(MONDAY, 80.0, 60.0, 0.0, 39.0, 80.0, 9.1, 9.1, 39.0)

    assert suggest.describe(today, ran)["is_done"] is True
    assert suggest.describe(today, None)["is_done"] is False


def test_a_few_strides_do_not_mark_today_done():
    today = suggest.Suggestion(MONDAY, "easy", 30.0, 40.0)
    strides = Day(MONDAY, 8.0, 0.0, 0.0, 6.0, 8.0, 1.2, 1.2, 6.0)

    assert suggest.describe(today, strides)["is_done"] is False


def test_only_today_can_be_done():
    tomorrow = suggest.Suggestion(MONDAY + timedelta(days=1), "easy", 30.0, 40.0)
    ran = Day(MONDAY, 80.0, 60.0, 0.0, 39.0, 80.0, 9.1, 9.1, 39.0)

    assert suggest.describe(tomorrow, ran)["is_done"] is False


# Preferred days and moves. The week of MONDAY is a hills block: hills is the main session, threshold the upkeep.


def sessions(plan: dict) -> dict[int, str]:
    return {d.weekday(): s.session["type"] for d, s in plan.items() if s.kind == "quality"}


def codes(s) -> list[str]:
    return [r["code"] for r in s.reasons]


def test_sessions_go_to_their_preferred_days():
    plan, _ = suggest.plan(view(MONDAY, preferred={"hills": 1, "threshold": 3}))

    assert sessions(plan) == {1: "hills", 3: "threshold"}
    assert "preferred_day" in codes(plan[MONDAY + timedelta(days=1)])


def test_a_preferred_day_next_to_the_long_run_is_not_used():
    plan, _ = suggest.plan(view(MONDAY, preferred={"hills": 5}))

    assert 5 not in sessions(plan)
    assert set(sessions(plan).values()) == {"hills", "threshold"}


def test_a_moved_session_takes_its_new_day_and_the_other_avoids_its_neighbours():
    wednesday = MONDAY + timedelta(days=2)
    plan, _ = suggest.plan(view(MONDAY, moves={"main": wednesday}))

    assert sessions(plan)[2] == "hills"
    assert "moved" in codes(plan[wednesday])
    assert not {1, 3} & set(sessions(plan))


def test_a_move_beats_a_preferred_day():
    thursday = MONDAY + timedelta(days=3)
    plan, _ = suggest.plan(view(MONDAY, preferred={"hills": 1}, moves={"main": thursday}))

    assert sessions(plan)[3] == "hills"


def test_the_long_run_can_move_to_saturday():
    saturday = MONDAY + timedelta(days=5)
    plan, _ = suggest.plan(view(MONDAY, moves={"long": saturday}))

    assert plan[saturday].kind == "long"
    assert plan[saturday + timedelta(days=1)].kind == "easy"
    assert 4 not in sessions(plan), "no session the day before the long run"


def test_a_move_onto_a_day_that_must_stay_easy_is_not_applied():
    tuesday = MONDAY + timedelta(days=1)
    days = routine(MONDAY + timedelta(days=7))
    plan, _ = suggest.plan(view(tuesday, days, signals=["hrv_below"], moves={"main": tuesday}))

    assert plan[tuesday].kind == "easy"
    assert "move_blocked" in codes(plan[tuesday])


def test_sessions_moved_next_to_each_other_are_kept_and_said_once():
    thursday, friday = MONDAY + timedelta(days=3), MONDAY + timedelta(days=4)
    plan, _ = suggest.plan(view(MONDAY, moves={"upkeep": thursday, "main": friday}))

    assert sessions(plan) == {3: "threshold", 4: "hills"}
    assert codes(plan[friday]).count("back_to_back") == 1
    assert "back_to_back" not in codes(plan[thursday])


def _hard_tuesday(until: date) -> dict:
    """The routine up to the Monday, then a session run on Tuesday."""
    days = routine(MONDAY)
    tuesday = MONDAY + timedelta(days=1)
    days[tuesday] = Day(tuesday, 100.0, 80.0, 0.0, 50.0, 100.0, 10.0, 10.0, 50.0)
    return {d: x for d, x in days.items() if d < until}


def test_the_session_left_is_the_one_not_run_on_its_preferred_day():
    wednesday = MONDAY + timedelta(days=2)
    plan, _ = suggest.plan(view(wednesday, _hard_tuesday(wednesday), preferred={"hills": 1, "threshold": 3}))

    assert sessions(plan) == {3: "threshold"}


def test_the_session_left_is_the_one_not_run_on_the_day_it_was_moved_to():
    wednesday = MONDAY + timedelta(days=2)
    days = _hard_tuesday(wednesday)
    plan, _ = suggest.plan(view(wednesday, days, moves={"main": MONDAY + timedelta(days=1)}))

    assert set(sessions(plan).values()) == {"threshold"}


def test_a_preferred_day_that_cannot_hold_the_session_says_so():
    plan, _ = suggest.plan(view(MONDAY, preferred={"hills": 5}))

    hills = next(s for s in plan.values() if s.kind == "quality" and s.session["type"] == "hills")
    assert {"code": "preferred_unavailable", "day": (MONDAY + timedelta(days=5)).isoformat()} in hills.reasons


def test_the_day_after_a_moved_long_run_is_a_short_easy_run():
    saturday = MONDAY + timedelta(days=5)
    plan, _ = suggest.plan(view(MONDAY, moves={"long": saturday}))

    sunday = plan[saturday + timedelta(days=1)]
    assert (sunday.kind, sunday.minutes, sunday.optional) == ("easy", suggest.OPTIONAL_MINUTES, True)
    assert "after_long" in codes(sunday)


def test_saturday_no_longer_offers_the_long_run_once_it_moved_elsewhere():
    thursday = MONDAY + timedelta(days=3)
    plan, _ = suggest.plan(view(MONDAY, moves={"long": thursday}))

    assert plan[thursday].kind == "long"
    assert "or_long_run" not in codes(plan[MONDAY + timedelta(days=5)])


def rated(days: dict[date, Day], low: int = 0, high: int = 0, session: float = 7.0, easy: float = 4.0) -> dict:
    """
    The athlete's usual ratings on every run, sessions and easy runs each at their own level; the last `low`
    sessions two points under it and the last `high` easy runs two points over it.
    """
    runs = sorted((d for d in days.values() if d.ran), key=lambda d: d.day, reverse=True)
    sessions_seen = easy_seen = 0
    for d in runs:
        if d.hard:
            sessions_seen += 1
            rpe = session - 2 if sessions_seen <= low else session
        else:
            easy_seen += 1
            rpe = easy + 2 if easy_seen <= high else easy
        d.rated = suggest.Rated(rpe, d.load, d.run_minutes, d.score)
    return days


def quality(plan: dict) -> dict[str, dict]:
    return {s.session["type"]: s.session for s in plan.values() if s.kind == "quality"}


def test_sessions_that_felt_easier_than_usual_hold_more_work():
    usual = quality(suggest.plan(view(MONDAY, rated(routine(MONDAY, weeks=44))))[0])
    plan, _ = suggest.plan(view(MONDAY, rated(routine(MONDAY, weeks=44), low=4)))
    easier = quality(plan)

    assert easier["hills"]["reps"] == usual["hills"]["reps"] + 1
    assert easier["threshold"]["reps"] == usual["threshold"]["reps"]
    assert easier["threshold"]["rep_seconds"] == round(usual["threshold"]["rep_seconds"] * 1.1 / 30) * 30
    assert all("rating_more_work" in codes(s) for s in plan.values() if s.kind == "quality")


def test_easy_runs_that_felt_harder_than_usual_are_shorter():
    usual = suggest.plan(view(MONDAY, rated(routine(MONDAY, weeks=44))))[0]
    harder = suggest.plan(view(MONDAY, rated(routine(MONDAY, weeks=44), high=6)))[0]

    for d, s in harder.items():
        if s.kind == "easy" and not s.optional:
            assert s.minutes == pytest.approx(usual[d].minutes * 0.8)
            assert "rating_shorter" in codes(s)
    assert harder[MONDAY + timedelta(days=6)].distance_km == usual[MONDAY + timedelta(days=6)].distance_km


def test_one_odd_rating_or_no_rating_at_all_changes_nothing():
    unrated = suggest.plan(view(MONDAY))[0]
    for days in (rated(routine(MONDAY, weeks=44)), rated(routine(MONDAY, weeks=44), low=1)):
        plan = suggest.plan(view(MONDAY, days))[0]
        assert {d: (s.minutes, s.session) for d, s in plan.items()} == {
            d: (s.minutes, s.session) for d, s in unrated.items()
        }


def test_a_lighter_week_keeps_its_light_sessions():
    signs = {"monday_signals": ["sleep_below_usual"]}
    usual = quality(suggest.plan(view(MONDAY, rated(routine(MONDAY, weeks=44)), **signs))[0])
    easier = quality(suggest.plan(view(MONDAY, rated(routine(MONDAY, weeks=44), low=4), **signs))[0])
    assert easier == usual


def test_a_step_wears_off_after_four_weeks_without_a_new_one():
    days = rated(routine(MONDAY, weeks=44), low=4)
    assert suggest.rating_steps(view(MONDAY, days)) == {"hard": 1, "easy": 0}
    later = MONDAY + timedelta(days=suggest.RATING_DECAY_DAYS + 7)
    assert suggest.rating_steps(view(later, days)) == {"hard": 0, "easy": 0}


def test_a_race_and_a_session_left_at_one_are_not_read():
    race = Day(MONDAY, load=200.0, high=180.0, run_minutes=60.0)
    race.rated = suggest.Rated(9.0, 200.0, 60.0, 4.5, race=True)
    unset = Day(MONDAY, load=100.0, high=80.0, run_minutes=50.0)
    unset.rated = suggest.Rated(1.0, 100.0, 50.0, 2.0)
    easy = Day(MONDAY, load=40.0, run_minutes=35.0)
    easy.rated = suggest.Rated(1.0, 40.0, 35.0, 0.0)
    assert race.rating is None and unset.rating is None
    assert easy.rating is easy.rated


def test_the_rating_of_a_day_is_the_one_of_its_heaviest_run():
    def run(activity_id: int, hour: int, minutes: float, rpe: float | None):
        return SimpleNamespace(
            activity_id=activity_id,
            day=MONDAY,
            start=datetime(2026, 11, 30, hour),
            sport="running",
            minutes=minutes,
            distance=minutes * 180.0,
            speed_score=1.0,
            repetition_seconds=0.0,
            rpe=rpe,
            race=False,
        )

    runs = [run(1, 8, 6.0, 1.0), run(2, 9, 40.0, 7.0), run(3, 10, 8.0, 2.0)]
    parts = {a.activity_id: {"load": a.minutes * 1.5, "high": 0.0, "fast_seconds": 0.0} for a in runs}
    day = suggest.gather(runs, parts, MONDAY + timedelta(days=1))[MONDAY]
    assert day.rated == suggest.Rated(7.0, 60.0, 40.0, 0.0)


def test_a_rating_still_off_keeps_the_step_past_four_weeks():
    days = routine(MONDAY, weeks=44)
    for d in days.values():
        if d.ran:
            d.rated = suggest.Rated(5.0 if d.hard else 4.0, d.load, d.run_minutes, d.score)
    first_low = MONDAY - timedelta(days=suggest.RATING_DECAY_DAYS + 30)
    for d in days.values():
        if d.ran and d.hard and d.day < first_low:
            d.rated = suggest.Rated(7.0, d.load, d.run_minutes, d.score)
    mornings = [first_low + timedelta(days=i) for i in range(30, (MONDAY - first_low).days + 1)]
    assert {suggest.rating_steps(view(d, days))["hard"] for d in mornings} == {suggest.RATING_STEPS}


def test_the_easy_days_a_big_day_or_a_lighter_week_ask_for_are_left_as_they_are():
    race = MONDAY - timedelta(days=1)
    for signs in ({}, {"monday_signals": ["sleep_below_usual"]}):
        plans = []
        for high in (0, 6):
            days = rated(routine(MONDAY, weeks=44), high=high)
            if not signs:
                days[race] = Day(race, 204.0, 202.0, 1200.0, 67.0, 204.0, 17.0, 17.0)
            plans.append(suggest.plan(view(MONDAY, days, **signs))[0])
        usual, harder = plans
        owed = range(3) if not signs else range(7)
        for i in owed:
            d = MONDAY + timedelta(days=i)
            if harder[d].kind == "easy":
                assert harder[d].minutes == usual[d].minutes


def outings(*sports: tuple[int, date, str, float]) -> tuple[list, dict]:
    """Activities of a sport on a day, each with a load and a sustained part high enough for a session."""
    out = [activity(day, activity_id, minutes, sport=sport) for activity_id, day, sport, minutes in sports]
    parts = {a.activity_id: {"load": a.minutes * 1.5, "high": 40.0 if a.sport != "running" else 0.0} for a in out}
    return out, {key: {**part, "fast_seconds": 0.0} for key, part in parts.items()}


def test_a_strength_session_on_a_day_without_a_run_leaves_the_days_as_they_were():
    tuesday = MONDAY + timedelta(days=1)
    alone, alone_parts = outings((1, MONDAY, "running", 40.0))
    both, parts = outings((1, MONDAY, "running", 40.0), (2, tuesday, "strength", 40.0))
    before = MONDAY + timedelta(days=2)
    assert suggest.gather(both, parts, before) == suggest.gather(alone, alone_parts, before)


def test_a_crossfit_session_does_not_weigh_either():
    tuesday = MONDAY + timedelta(days=1)
    alone, alone_parts = outings((1, MONDAY, "running", 40.0))
    crossfit = activity(tuesday, 2, 40.0, sport="strength", sub_sport="crossfit")
    parts = {**alone_parts, 2: {"load": 60.0, "high": 40.0, "fast_seconds": 0.0}}
    before = MONDAY + timedelta(days=2)
    assert suggest.gather([*alone, crossfit], parts, before) == suggest.gather(alone, alone_parts, before)


def test_a_strength_session_on_the_day_of_an_easy_run_adds_nothing_to_it():
    alone, alone_parts = outings((1, MONDAY, "running", 40.0))
    both, parts = outings((1, MONDAY, "running", 40.0), (2, MONDAY, "strength", 40.0))
    before = MONDAY + timedelta(days=1)
    run, day = suggest.gather(alone, alone_parts, before)[MONDAY], suggest.gather(both, parts, before)[MONDAY]
    assert (day.load, day.high, day.hard) == (run.load, run.high, run.hard) == (60.0, 0.0, False)


def test_a_ride_still_weighs_on_its_day():
    ride, parts = outings((1, MONDAY, "cycling", 40.0))
    day = suggest.gather(ride, parts, MONDAY + timedelta(days=1))[MONDAY]
    assert (day.load, day.high, day.hard, day.ran) == (60.0, 40.0, True, False)


def rides(*given: tuple[date, float, float], sport: str = "cycling") -> dict[date, Day]:
    """Days of one outing of another sport each, given as day, load and sustained load, as `gather` reads them."""
    out = [activity(d, 900 + i, 60.0, sport=sport) for i, (d, _, _) in enumerate(given)]
    parts = {
        a.activity_id: {"load": load, "high": high, "fast_seconds": 0.0}
        for a, (_, load, high) in zip(out, given, strict=True)
    }
    return suggest.gather(out, parts, max(d for d, _, _ in given) + timedelta(days=1), days=10_000)


def with_ride(run: Day, ride: Day) -> Day:
    """A day of running with the outing of another sport added to it, as if both had been gathered together."""
    added = [f.name for f in fields(Day) if isinstance(getattr(run, f.name), float)]
    return replace(run, **{name: getattr(run, name) + getattr(ride, name) for name in added})


EASY_RIDE = (90.0, 10.0)  # neither a session nor heavy enough to ask for an easy day


def footings(plan: dict) -> dict[date, int]:
    return {d: round(s.minutes) for d, s in plan.items() if s.kind == "easy"}


def test_a_ride_is_no_running_load_and_a_run_beside_it_keeps_its_own():
    ride, parts = outings((1, MONDAY, "cycling", 40.0))
    day = suggest.gather(ride, parts, MONDAY + timedelta(days=1))[MONDAY]
    assert (day.load, day.high, day.hard, day.ran, day.run_load) == (60.0, 40.0, True, False, 0.0)
    both, parts = outings((1, MONDAY, "cycling", 40.0), (2, MONDAY, "running", 40.0))
    day = suggest.gather(both, parts, MONDAY + timedelta(days=1))[MONDAY]
    assert (day.load, day.high, day.run_load) == (120.0, 40.0, 60.0)


def test_rides_on_days_without_running_leave_the_runs_of_the_week_as_they_were():
    runs = {d: x for d, x in routine(MONDAY, weeks=8).items() if d.weekday() != 3}
    free = [d for i in range(1, 57) if (d := MONDAY - timedelta(days=i)).weekday() in (3, 5)]
    ridden = rides(*((d, *EASY_RIDE) for d in free))
    assert len(ridden) == 16 and all(x.recover == 0 for x in ridden.values())
    alone_plan, alone = suggest.plan(view(MONDAY, runs))
    plan, week = suggest.plan(view(MONDAY, runs | ridden))
    assert footings(alone_plan)
    assert footings(plan) == footings(alone_plan)
    assert week["target"] == pytest.approx(alone["target"])
    assert week["projected"] == pytest.approx(alone["projected"])


def test_a_ride_done_this_week_leaves_the_days_ahead_as_they_were():
    tuesday, wednesday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=2)
    days = routine(MONDAY + timedelta(days=7))
    ridden = days | {tuesday: with_ride(days[tuesday], rides((tuesday, *EASY_RIDE))[tuesday])}
    assert ridden[tuesday].recover == days[tuesday].recover
    alone, _ = suggest.plan(view(wednesday, days))
    plan, _ = suggest.plan(view(wednesday, ridden))
    assert footings(alone)
    assert footings(plan) == footings(alone)
    assert {d: s.kind for d, s in plan.items()} == {d: s.kind for d, s in alone.items()}


def test_a_hard_ride_the_day_before_keeps_today_easy_and_counts_as_a_session():
    tuesday, wednesday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=2)
    days = routine(MONDAY + timedelta(days=7))
    days[tuesday] = rides((tuesday, 90.0, 60.0))[tuesday]
    assert days[tuesday].hard and not days[tuesday].ran
    plan, _ = suggest.plan(view(wednesday, days))
    assert plan[wednesday].kind == "easy"
    assert plan[wednesday].reasons[0]["code"] == "after_recover"
    assert sum(1 for s in plan.values() if s.kind == "quality") == 1


def test_an_easy_run_on_the_day_of_a_hard_ride_is_no_session_and_keeps_its_own_rate():
    days = {}
    for i in range(1, 4):
        d = MONDAY - timedelta(days=2 * i)
        both, parts = outings((1, d, "cycling", 40.0), (2, d, "running", 40.0))
        days[d] = suggest.gather(both, parts, d + timedelta(days=1))[d]
        assert days[d].hard
    for i in range(4, 6):
        d = MONDAY - timedelta(days=2 * i)
        days[d] = with_ride(Day(d, 100.0, 80.0, 0.0, 50.0, 100.0, 10.0, 10.0, 50.0), rides((d, *EASY_RIDE))[d])
    easy_rate, quality_load, _ = suggest.rates(view(MONDAY, days), MONDAY)
    assert (easy_rate, quality_load) == (60.0 / 40.0, 100.0)


def test_a_big_hike_in_weeks_almost_without_running_still_asks_for_a_gradual_return():
    days = {d: x for d, x in routine(MONDAY).items() if d < MONDAY - timedelta(days=14)}
    saturdays = [MONDAY - timedelta(days=7 * k - 5) for k in (1, 2)]
    for d in saturdays:
        days[d] = Day(d, 140.0, 0.0, 0.0, 90.0, 140.0, 16.0, 16.0, 90.0)
    hike = rides((saturdays[0] + timedelta(days=1), 600.0, 30.0), sport="hiking")
    target, why = suggest.week_target(view(MONDAY, days | hike), MONDAY)
    assert why == {"code": "gradual_return", "best_recent": 140.0}
    assert target == pytest.approx(suggest.WEEK_STEP * 140.0)

    one_week = {d: x for d, x in routine(MONDAY).items() if d < MONDAY - timedelta(days=7)}
    _, why = suggest.week_target(view(MONDAY, one_week | hike), MONDAY)
    assert why["code"] != "gradual_return"


def test_a_day_behind_and_today_count_the_run_and_not_the_ride():
    both, parts = outings((1, MONDAY, "cycling", 40.0), (2, MONDAY, "running", 40.0))
    assert suggest.done_day(suggest.gather(both, parts, MONDAY + timedelta(days=1))[MONDAY])["load"] == 60
    ride, parts = outings((1, MONDAY, "cycling", 40.0))
    assert suggest.done_day(suggest.gather(ride, parts, MONDAY + timedelta(days=1))[MONDAY])["load"] == 0

    runs = [(i, MONDAY - timedelta(days=i), "running", 45.0) for i in range(1, 120, 2)]
    activities, parts = outings(*runs, (200, MONDAY, "cycling", 40.0), (0, MONDAY, "running", 40.0))
    comp = SimpleNamespace(markers=lambda d: dict.fromkeys(("hrv", "resting_hr", "sleep")), resting={}, hrv_values={})
    out = suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, MONDAY)[0]
    assert out["done_today"]["load"] == 60


def test_the_load_done_and_projected_leave_a_ride_out():
    tuesday, thursday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=3)
    days = routine(MONDAY + timedelta(days=7))
    ridden = days | {tuesday: with_ride(days[tuesday], rides((tuesday, *EASY_RIDE))[tuesday])}
    _, alone = suggest.plan(view(thursday, days))
    _, week = suggest.plan(view(thursday, ridden))
    assert week["done"] == pytest.approx(alone["done"])
    assert week["projected"] == pytest.approx(alone["projected"])


def test_nothing_is_done_today_on_a_day_of_strength_only():
    runs = [(i, MONDAY - timedelta(days=i), "running", 45.0) for i in range(1, 120, 2)]
    activities, parts = outings(*runs, (0, MONDAY, "strength", 40.0))
    comp = SimpleNamespace(markers=lambda d: dict.fromkeys(("hrv", "resting_hr", "sleep")), resting={}, hrv_values={})
    out = suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, MONDAY)[0]
    assert out["done_today"] is None


def opened(*outings: tuple[int, int, str, float]) -> Day:
    """MONDAY as gathered from outings given as id, hour, sport and load."""
    out = [
        SimpleNamespace(
            activity_id=activity_id,
            day=MONDAY,
            start=datetime(2026, 11, 30, hour),
            sport=sport,
            minutes=40.0,
            distance=40.0 * 180.0,
            speed_score=1.0,
            repetition_seconds=0.0,
            rpe=None,
            race=False,
        )
        for activity_id, hour, sport, _ in outings
    ]
    parts = {activity_id: {"load": load, "high": 0.0, "fast_seconds": 0.0} for activity_id, _, _, load in outings}
    return suggest.gather(out, parts, MONDAY + timedelta(days=1)).get(MONDAY) or Day(MONDAY)


def test_a_day_of_two_runs_opens_on_the_heavier_one():
    assert suggest.done_day(opened((7, 8, "running", 40.0), (3, 18, "running", 70.0)))["activity_id"] == 3
    assert suggest.done_day(opened((7, 8, "running", 70.0), (3, 18, "running", 40.0)))["activity_id"] == 7


def test_a_day_of_two_runs_of_equal_load_opens_on_the_first_one():
    assert suggest.done_day(opened((3, 18, "running", 50.0), (7, 8, "running", 50.0)))["activity_id"] == 7


def test_a_day_without_a_run_opens_on_nothing():
    ride = opened((5, 9, "cycling", 90.0))
    strength = opened((5, 9, "strength", 90.0))
    assert ride.load == 90.0
    assert [suggest.done_day(d)["activity_id"] for d in (ride, strength, Day(MONDAY))] == [None, None, None]


def test_a_ride_heavier_than_the_run_leaves_the_day_on_the_run():
    assert suggest.done_day(opened((5, 9, "cycling", 90.0), (6, 18, "running", 30.0)))["activity_id"] == 6


def test_today_opens_on_its_heaviest_run():
    runs = [(i, MONDAY - timedelta(days=i), "running", 45.0) for i in range(1, 120, 2)]
    activities, parts = outings(*runs, (500, MONDAY, "running", 20.0), (501, MONDAY, "running", 50.0))
    comp = SimpleNamespace(markers=lambda d: dict.fromkeys(("hrv", "resting_hr", "sleep")), resting={}, hrv_values={})
    out = suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, MONDAY)[0]
    assert out["done_today"]["activity_id"] == 501


def built(lifted: bool = True, paused: frozenset[date] = frozenset()) -> dict:
    """The suggestion of MONDAY after four months of runs, with or without a strength session that morning."""
    runs = [(i, MONDAY - timedelta(days=i), "running", 45.0) for i in range(1, 120, 2)]
    activities, parts = outings(*runs, *([(0, MONDAY, "strength", 40.0)] if lifted else []))
    comp = SimpleNamespace(markers=lambda d: dict.fromkeys(("hrv", "resting_hr", "sleep")), resting={}, hrv_values={})
    return suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, MONDAY, paused)[0]


def test_a_strength_session_done_this_monday_is_the_first_of_the_week_and_stays_out_of_the_days():
    out = built()
    first = out["strength"]["sessions"][0]
    assert (first["is_done"], first["day"]) == (True, MONDAY.isoformat())
    assert out["days"] == built(lifted=False)["days"]


def test_no_strength_session_is_given_on_a_day_of_pause():
    assert built()["strength"]["sessions"]
    assert built(paused=frozenset({MONDAY}))["strength"]["sessions"] == []


QUIET = dict.fromkeys(("hrv", "resting_hr", "sleep"))
ILL = {"hrv": None, "resting_hr": {"elevated": False, "acute": True}, "sleep": None}
LOW_HRV = {"hrv": {"below": True}, "resting_hr": None, "sleep": None}


def suggested(today: date, signs: dict[date, dict] | None = None, lifts: tuple[date, ...] = ()) -> dict:
    """The suggestion of a day after four months of runs, with the recovery markers of some mornings."""
    runs = [(i, today - timedelta(days=i), "running", 45.0) for i in range(1, 120, 2)]
    activities, parts = outings(*runs, *((1000 + k, d, "strength", 40.0) for k, d in enumerate(lifts)))
    marks = signs or {}
    comp = SimpleNamespace(markers=lambda d: marks.get(d, QUIET), resting={}, hrv_values={})
    return suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, today)[0]


def to_come(out: dict) -> list[str]:
    return [s["day"] for s in out["strength"]["sessions"] if not s["is_done"]]


def test_signals_this_morning_keep_the_strength_session_off_today():
    saturday = MONDAY + timedelta(days=5)
    tuesday = MONDAY + timedelta(days=1)
    assert to_come(suggested(saturday, lifts=(tuesday,))) == [saturday.isoformat()]
    assert to_come(suggested(saturday, {saturday: ILL}, (tuesday,))) == [(saturday + timedelta(days=1)).isoformat()]


def test_session_a_comes_first_in_an_even_week_from_the_cycle_start_and_b_in_an_odd_one():
    assert (MONDAY - suggest.CYCLE_START).days // 7 % 2 == 0
    assert [s["slot"] for s in suggested(MONDAY)["strength"]["sessions"]] == ["a", "b"]
    assert [s["slot"] for s in suggested(MONDAY + timedelta(days=7))["strength"]["sessions"]] == ["b", "a"]


def test_a_lighter_running_week_lightens_the_strength_sessions():
    tuesday = MONDAY + timedelta(days=1)
    out = suggested(tuesday, {MONDAY: LOW_HRV})
    assert out["week"]["mode"] == "light" and out["held"] == [] and out["signals"] == []
    sessions = out["strength"]["sessions"]
    assert sessions and all(s["is_light"] for s in sessions)


def test_the_strength_sessions_follow_the_quality_days_of_the_running_week():
    out = suggested(MONDAY)
    quality = {d["day"] for d in out["days"] if d["kind"] == "quality"}
    assert out["days"][1]["kind"] == "quality", "a session tomorrow: today is its eve"
    assert set(to_come(out)) == quality
    assert MONDAY.isoformat() not in to_come(out)


def test_a_moved_strength_session_leaves_the_run_plan_as_it_is():
    wednesday, thursday = MONDAY + timedelta(days=2), MONDAY + timedelta(days=3)
    for runs in ({}, {"main": wednesday}):
        for strength in ({"strength_a": wednesday}, {"strength_b": thursday}):
            assert suggest.plan(view(MONDAY, moves={**runs, **strength})) == suggest.plan(view(MONDAY, moves=runs))


# The long run of the first and third week of a block takes the block's form.
BAND = (250.0, 240.0)  # marathon pace of the day, then the athlete's own curve's, s/km
STEADY = {date(2026, 12, 28): (2, 600), date(2027, 1, 11): (2, 720)}  # threshold block, weeks 1 and 3
SURGES = {date(2026, 11, 2): (6, 30), date(2026, 11, 16): (8, 30)}  # VO2max block
HILLS = (MONDAY, date(2026, 12, 14))
NO_FORM = (
    date(2027, 1, 4),
    date(2027, 1, 18),
    date(2026, 11, 9),
    date(2026, 11, 23),
    date(2026, 12, 7),
    date(2026, 12, 21),
)
FORM_CODES = {"long_steady", "long_surges", "long_hills", "long_easy_light", "long_easy_return", "long_kept_easy"}


def long_day(v: View) -> tuple[suggest.Suggestion, dict]:
    plan, week = suggest.plan(v)
    sunday = plan[suggest.monday(v.day) + timedelta(days=6)]
    assert sunday.kind == "long"
    return sunday, week


def this_week(today: date, long_km: float = LONG_KM) -> dict[date, Day]:
    """The routine up to the Monday, its last week a lighter one, then the runs of this week before today."""
    start = suggest.monday(today)
    days = routine(start, long_km=long_km)
    days.update({d: x for d, x in routine(start + timedelta(days=7), long_km=long_km).items() if d >= start})
    return days


@pytest.mark.parametrize(
    ("monday_", "form", "reps"),
    [(d, "steady", r) for d, r in STEADY.items()]
    + [(d, "surges", r) for d, r in SURGES.items()]
    + [(d, "hills", None) for d in HILLS],
)
def test_the_long_run_of_the_first_and_third_week_takes_the_form_of_the_block(monday_, form, reps):
    assert suggest.block(monday_)[1] in (0, 2)
    sunday, week = long_day(view(monday_, long_marathon_band=BAND))
    assert week["mode"] == "normal"
    assert codes(sunday)[-2:] == [f"long_{form}", "long_basis"]
    if reps is None:
        assert sunday.session is None
        assert sunday.distance_km == long_day(view(monday_))[0].distance_km, "only a steady long run is held back"
        return
    x = sunday.session
    assert x["type"] == form and not x["main"]
    assert (x["reps"], x["rep_seconds"]) == reps
    assert (x["pace_slow"], x["pace_fast"]) == (BAND if form == "steady" else (214.0, 205.0))


@pytest.mark.parametrize("monday_", NO_FORM)
def test_the_long_run_of_the_second_and_fourth_week_stays_easy(monday_):
    assert suggest.block(monday_)[1] in (1, 3)
    sunday, _ = long_day(view(monday_, long_marathon_band=BAND))
    assert sunday.session is None
    assert not FORM_CODES & set(codes(sunday))
    assert sunday.distance_km == long_day(view(monday_))[0].distance_km


@pytest.mark.parametrize("monday_", [*STEADY, *SURGES])
def test_a_long_run_with_blocks_keeps_its_distance_and_its_phases_add_up(monday_):
    v = view(monday_, long_marathon_band=BAND)
    sunday, _ = long_day(v)
    x = sunday.session
    assert x is not None
    phases = x["warmup_seconds"] + x["reps"] * x["rep_seconds"] + (x["reps"] - 1) * x["recovery_seconds"]
    assert phases + x["cooldown_seconds"] == x["seconds"]
    assert min(x["warmup_seconds"], x["cooldown_seconds"]) >= 900, "the blocks sit in the middle"
    assert sunday.minutes == pytest.approx(x["seconds"] / 60)
    assert sunday.km == sunday.distance_km
    easy_rate, _, usual_km = suggest.rates(v, monday_)
    assert sunday.distance_km >= suggest.LONG_MIN * usual_km
    assert sunday.load > sunday.minutes * easy_rate * 1.1, "the blocks weigh more than easy running"
    _, recent_km, _ = suggest.long_run(v, monday_)
    if x["type"] == "steady":
        assert sunday.distance_km <= recent_km, "not longer and harder the same week"
    elif suggest.block(monday_)[1] == 0:
        assert sunday.distance_km == pytest.approx(recent_km), "the first week of the block starts from the base"
    else:
        assert sunday.distance_km > recent_km


def test_a_steady_long_run_is_not_pushed_under_the_floor_of_a_long_run():
    monday_ = next(iter(STEADY))
    v = view(monday_, routine(monday_, long_km=10.5), long_marathon_band=(305.0, 295.0))
    _, recent_km, cap_km = suggest.long_run(v, monday_)
    floor = suggest.LONG_MIN * suggest.rates(v, monday_)[2]
    assert recent_km < floor <= cap_km
    sunday, _ = long_day(v)
    assert sunday.distance_km == pytest.approx(floor)
    assert sunday.session is not None


def test_a_narrow_marathon_band_is_widened_to_ten_seconds_around_its_middle():
    monday_ = next(iter(STEADY))
    sunday, _ = long_day(view(monday_, long_marathon_band=(244.0, 243.0)))
    x = sunday.session
    assert x["pace_slow"] - x["pace_fast"] == pytest.approx(10.0)
    assert (x["pace_slow"] + x["pace_fast"]) / 2 == pytest.approx(243.5)


def test_without_a_marathon_pace_the_long_run_has_no_blocks_and_says_nothing():
    for monday_ in STEADY:
        sunday, _ = long_day(view(monday_))
        assert sunday.session is None
        assert not FORM_CODES & set(codes(sunday))


@pytest.mark.parametrize("monday_", HILLS)
def test_the_long_run_of_the_hills_block_takes_its_hills_only_with_a_known_level(monday_):
    name, week = suggest.block(monday_)
    assert name == "hills" and week in (0, 2)
    known, _ = long_day(view(monday_, long_marathon_band=BAND))
    unknown, _ = long_day(view(monday_, level_known=False))

    assert "long_hills" in codes(known)
    assert unknown.session is None
    assert "long_hills" not in codes(unknown), codes(unknown)


def test_a_lighter_week_keeps_the_long_run_easy_and_says_so():
    monday_ = next(iter(STEADY))
    sunday, week = long_day(view(monday_, long_marathon_band=BAND, monday_signals=["sleep_below_usual"]))
    assert week["mode"] == "light"
    assert sunday.session is None
    assert codes(sunday)[-2:] == ["long_easy_light", "long_basis"]


def test_a_long_run_soon_after_a_stop_stays_easy_from_the_first_morning():
    days = {d: x for d, x in routine(MONDAY).items() if (MONDAY - d).days > 8}
    v = view(MONDAY, days, long_marathon_band=BAND)
    assert suggest.restart(v) is not None
    sunday, _ = long_day(v)
    assert codes(sunday)[-2:] == ["long_easy_return", "long_basis"]


def test_a_long_run_soon_after_a_stop_stays_easy_once_the_easy_days_of_the_return_are_over():
    thursday = MONDAY + timedelta(days=3)
    sunday, _ = long_day(view(thursday, this_week(thursday), long_marathon_band=BAND))
    assert "long_hills" in codes(sunday)
    days = this_week(thursday)
    for k in range(3, 7):  # nothing run from Tuesday to Saturday of last week, back on Sunday
        days.pop(MONDAY - timedelta(days=k))
    v = view(thursday, days, long_marathon_band=BAND)
    assert suggest.restart(v) is None, "this morning no longer asks for easy days"
    sunday, _ = long_day(v)
    assert codes(sunday)[-2:] == ["long_easy_return", "long_basis"]


def test_a_long_run_shortened_by_this_mornings_signs_stays_easy():
    today = MONDAY + timedelta(days=6)
    sunday, _ = long_day(view(today, this_week(today), signals=["hrv_below"], long_marathon_band=BAND))
    assert codes(sunday) == ["long_shortened", "long_kept_easy", "long_basis"]


def test_a_long_run_halved_after_a_big_day_stays_easy():
    monday_ = next(iter(STEADY))
    wednesday, thursday = monday_ + timedelta(days=2), monday_ + timedelta(days=3)
    days = this_week(thursday, long_km=35.0)
    days[wednesday] = Day(wednesday, 300.0, 130.0, 0.0, 120.0, 300.0, 25.0, 25.0, 120.0)
    assert days[wednesday].recover == 2
    sunday, _ = long_day(view(thursday, days, long_marathon_band=BAND))
    assert sunday.session is None
    assert codes(sunday) == ["long_halved", "long_kept_easy", "long_basis"]


def test_a_goal_past_its_general_phase_gives_the_long_run_no_form():
    races = {"10k": {"seconds": 2380.0, "low": 2320.0, "high": 2450.0}}
    general = suggest.Goal(date(2027, 3, 7), 10000.0, "10k")
    specific = suggest.Goal(date(2027, 1, 10), 10000.0, "10k")
    for race, form in ((general, ["long_hills"]), (specific, [])):
        v = view(MONDAY, goal=race, races=races, long_marathon_band=BAND)
        assert suggest.countdown(v, MONDAY).phase == ("general" if form else "specific")
        sunday, _ = long_day(v)
        assert [c for c in codes(sunday) if c in FORM_CODES] == form


@pytest.mark.parametrize("monday_", [*STEADY, *SURGES, *HILLS])
def test_the_form_of_the_long_run_leaves_the_kind_of_the_other_days_as_it_was(monday_, monkeypatch):
    shaped = kinds(view(monday_, long_marathon_band=BAND))
    monkeypatch.setattr(suggest, "LONG_FORM_WEEKS", (), raising=False)
    assert kinds(view(monday_, long_marathon_band=BAND)) == shaped


def test_a_stop_counts_for_the_long_run_until_two_weeks_before_its_sunday():
    def back_on(first_back: date, days_off: int) -> list[str]:
        days = routine(MONDAY)
        for k in range(1, days_off + 1):
            days.pop(first_back - timedelta(days=k), None)
        v = view(MONDAY, days, long_marathon_band=BAND)
        assert suggest.restart(v) is None
        sunday, _ = long_day(v)
        return codes(sunday)

    sunday = MONDAY + timedelta(days=6)
    assert "long_easy_return" in back_on(sunday - timedelta(days=14), 5)
    assert "long_hills" in back_on(sunday - timedelta(days=16), 4), "ten days before the morning, not two weeks"


def test_a_declared_pause_of_two_days_counts_as_a_stop_for_the_long_run():
    days = routine(MONDAY)
    pause = frozenset(MONDAY - timedelta(days=k) for k in (4, 5))
    for d in pause:
        days.pop(d)
    sunday, _ = long_day(view(MONDAY, days, long_marathon_band=BAND))
    assert "long_hills" in codes(sunday), "two days without a run are not a stop"
    sunday, _ = long_day(view(MONDAY, days, long_marathon_band=BAND, paused=pause))
    assert codes(sunday)[-2:] == ["long_easy_return", "long_basis"]


def test_a_steady_long_run_shortened_by_this_mornings_signs_keeps_the_distance_it_has_without_a_form():
    today = next(iter(STEADY)) + timedelta(days=6)
    shaped, _ = long_day(view(today, this_week(today), signals=["hrv_below"], long_marathon_band=BAND))
    plain, _ = long_day(view(today, this_week(today), signals=["hrv_below"]))
    assert "long_kept_easy" in codes(shaped)
    assert shaped.distance_km == plain.distance_km


def test_blocks_fit_on_a_long_run_counted_at_the_runner_s_easy_pace():
    monday_ = list(STEADY)[1]
    sunday, _ = long_day(view(monday_, routine(monday_, long_km=12.0), long_marathon_band=BAND))
    x = sunday.session
    assert x is not None, "12 km with 2 x 12 min at 4'05 hold 31 min easy at 5'30"
    assert (x["warmup_seconds"], x["cooldown_seconds"]) == (900, 940)


def test_blocks_that_do_not_fit_leave_the_long_run_as_it_is_without_a_form():
    monday_ = list(STEADY)[1]
    days = routine(monday_, long_km=11.5)
    sunday, _ = long_day(view(monday_, days, long_marathon_band=BAND))
    plain, _ = long_day(view(monday_, days))
    assert sunday.session is None
    assert not FORM_CODES & set(codes(sunday))
    assert sunday.distance_km == plain.distance_km
    assert sunday.distance_km > suggest.long_run(view(monday_, days), monday_)[1], "not held back for nothing"


def test_a_declared_pause_still_on_counts_as_a_stop_for_the_long_run():
    days = routine(MONDAY)
    pause = frozenset(MONDAY - timedelta(days=k) for k in (1, 2))
    days.pop(MONDAY - timedelta(days=1))
    sunday, _ = long_day(view(MONDAY, days, long_marathon_band=BAND))
    assert "long_hills" in codes(sunday), "two days without a run are not a stop"
    sunday, _ = long_day(view(MONDAY, days, long_marathon_band=BAND, paused=pause))
    assert codes(sunday)[-2:] == ["long_easy_return", "long_basis"]


# An endurance profile that keeps its speed over long durations: the upkeep of a block without work near the
# six-minute speed becomes that work. The week of MONDAY is the first of a hills block.
STRONG = {"long_end_strong": True}


def test_a_long_end_profile_turns_the_hills_block_upkeep_into_work_near_the_six_minute_speed():
    plan, week = suggest.plan(view(MONDAY, **STRONG))
    _, usual_week = suggest.plan(view(MONDAY))
    assert sessions(plan) == {1: "vo2max", 4: "hills"}
    tagged = [d.weekday() for d, s in plan.items() if "profile_upkeep" in codes(s)]
    assert tagged == [1]
    assert {"code": "profile_upkeep", "block": "hills"} in plan[MONDAY + timedelta(days=1)].reasons
    assert not any("block_upkeep" in codes(s) for s in plan.values())
    assert (week["block"], week["block_week"]) == (usual_week["block"], usual_week["block_week"]) == ("hills", 1)


@pytest.mark.parametrize("weeks", [4, 8])  # a threshold block, then a vo2max one
def test_a_long_end_profile_leaves_a_block_that_has_work_near_the_six_minute_speed_as_it_is(weeks):
    monday_ = MONDAY + timedelta(weeks=weeks)
    assert suggest.block(monday_)[0] in ("threshold", "vo2max")
    assert suggest.plan(view(monday_, **STRONG)) == suggest.plan(view(monday_))


def test_a_week_left_with_one_session_keeps_the_block_s_own():
    days = routine(MONDAY + timedelta(days=7))
    tuesday, thursday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=3)
    plan, _ = suggest.plan(view(thursday, days, recorded_roles={tuesday: "upkeep"}, **STRONG))
    assert sessions(plan) == {4: "hills"}
    assert not any("profile_upkeep" in codes(s) for s in plan.values())


def test_the_six_minute_upkeep_recorded_and_run_off_its_day_leaves_the_block_s_own():
    days = routine(MONDAY + timedelta(days=7))
    tuesday, thursday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=3)
    offered = suggest.describe(suggest.plan(view(tuesday, days, **STRONG))[0][tuesday])
    assert offered["kind"] == "quality" and "profile_upkeep" in [r["code"] for r in offered["reasons"]]

    role = suggest.recorded_role(offered)
    plan, _ = suggest.plan(view(thursday, days, recorded_roles={tuesday: role}, **STRONG))
    assert sessions(plan) == {4: "hills"}
    assert not any("profile_upkeep" in codes(s) for s in plan.values())


def test_without_a_record_a_session_run_off_its_day_stands_for_the_main_one_and_leaves_the_six_minute_upkeep():
    days = routine(MONDAY + timedelta(days=7))
    thursday, friday = MONDAY + timedelta(days=3), MONDAY + timedelta(days=4)
    plan, _ = suggest.plan(view(thursday, days, **STRONG))
    assert sessions(plan) == {4: "vo2max"}
    assert "profile_upkeep" in codes(plan[friday])


def test_a_lighter_week_gives_the_light_six_minute_session():
    signs = {"monday_signals": ["sleep_below_usual"]}
    light = quality(suggest.plan(view(MONDAY, **signs, **STRONG))[0])["vo2max"]
    assert (light["reps"], light["rep_seconds"]) == suggest.SESSIONS["vo2max"][2] == (6, 90)


def test_the_six_minute_upkeep_goes_to_the_day_the_athlete_prefers_for_it():
    plan, _ = suggest.plan(view(MONDAY, preferred={"vo2max": 2}, **STRONG))
    assert sessions(plan)[2] == "vo2max"
    assert "preferred_day" in codes(plan[MONDAY + timedelta(days=2)])


THRESHOLD_ON_FRIDAY = {"preferred": {"threshold": 4}}


def test_the_six_minute_upkeep_keeps_the_day_the_athlete_prefers_for_the_threshold_one():
    friday = MONDAY + timedelta(days=4)
    strong = suggest.plan(view(MONDAY, **THRESHOLD_ON_FRIDAY, **STRONG))[0]
    usual = suggest.plan(view(MONDAY, **THRESHOLD_ON_FRIDAY))[0]
    assert sessions(usual) == {1: "hills", 4: "threshold"}
    assert sessions(strong) == {1: "hills", 4: "vo2max"}
    assert "preferred_day" in codes(strong[friday])


def test_a_lone_day_left_holds_the_six_minute_upkeep_where_it_held_the_threshold_one():
    days = routine(MONDAY + timedelta(days=7))
    for weekday in (1, 2):
        days.pop(MONDAY + timedelta(days=weekday))
    thursday, friday = MONDAY + timedelta(days=3), MONDAY + timedelta(days=4)
    strong = suggest.plan(view(thursday, days, **THRESHOLD_ON_FRIDAY, **STRONG))[0]
    usual = suggest.plan(view(thursday, days, **THRESHOLD_ON_FRIDAY))[0]
    assert sessions(usual) == {4: "threshold"}
    assert sessions(strong) == {4: "vo2max"}
    assert strong[friday].load == usual[friday].load
    assert "profile_upkeep" in codes(strong[friday])


def test_a_session_run_on_the_threshold_s_preferred_day_is_the_upkeep_done_with_the_profile_too():
    days = routine(MONDAY + timedelta(days=7))
    days.pop(MONDAY + timedelta(days=1))
    saturday = MONDAY + timedelta(days=5)
    strong = suggest.plan(view(saturday, days, **THRESHOLD_ON_FRIDAY, **STRONG))[0]
    usual = suggest.plan(view(saturday, days, **THRESHOLD_ON_FRIDAY))[0]
    assert sessions(strong) == sessions(usual)
    assert [s.kind for s in strong.values()] == [s.kind for s in usual.values()]


def test_the_six_minute_upkeep_weighs_and_lasts_as_the_threshold_one():
    tuesday = MONDAY + timedelta(days=1)
    strong = suggest.plan(view(MONDAY, **STRONG))[0][tuesday]
    usual = suggest.plan(view(MONDAY))[0][tuesday]
    assert (strong.session["type"], usual.session["type"]) == ("vo2max", "threshold")
    assert strong.load == usual.load
    assert strong.minutes == usual.minutes


@pytest.mark.parametrize(
    ("name", "goal_week", "strong", "expected"),
    [
        ("hills", False, True, ("vo2max", True)),
        ("hills", False, False, ("threshold", False)),
        ("hills", True, True, ("threshold", False)),
        ("threshold", False, True, ("vo2max", False)),
        ("vo2max", False, True, ("threshold", False)),
    ],
)
def test_the_upkeep_follows_the_profile_only_outside_a_goal_week_and_where_it_changes_the_type(
    name, goal_week, strong, expected
):
    assert suggest.upkeep_type(name, goal_week, strong) == expected


# Running days set by the athlete. The usual week of `routine` runs six days: Monday to Friday and Sunday.


def planned(p: dict) -> list[int]:
    """Weekdays given a run rest would not do for."""
    return [d.weekday() for d, s in p.items() if s.kind in ("easy", "quality", "long") and not s.optional]


@pytest.mark.parametrize("n", [3, 4, 5, 6, 7])
def test_a_set_number_of_running_days_is_the_number_planned(n):
    plan, _ = suggest.plan(view(MONDAY, runs_per_week=n))

    assert len(planned(plan)) == n
    assert plan[MONDAY + timedelta(days=6)].kind == "long"


def test_three_running_days_hold_one_session_the_long_run_and_an_easy_run():
    plan, _ = suggest.plan(view(MONDAY, runs_per_week=3))

    assert sorted(s.kind for s in plan.values() if not s.optional) == ["easy", "long", "quality"]
    (main,) = [s for s in plan.values() if s.kind == "quality"]
    assert main.session["main"]


def test_four_running_days_still_hold_two_sessions():
    plan, _ = suggest.plan(view(MONDAY, runs_per_week=4))

    assert sum(1 for s in plan.values() if s.kind == "quality") == 2


def test_seven_running_days_add_the_saturday_rarely_run():
    plan, _ = suggest.plan(view(MONDAY, runs_per_week=7))

    assert planned(plan) == [0, 1, 2, 3, 4, 5, 6]
    assert plan[MONDAY + timedelta(days=5)].kind == "easy"


def test_a_set_number_of_days_brings_a_long_run_without_a_weekend_habit():
    days = {d: x for d, x in routine(MONDAY).items() if d.weekday() != 6}
    sunday = MONDAY + timedelta(days=6)

    assert suggest.plan(view(MONDAY, days))[0][sunday].kind != "long"
    plan, _ = suggest.plan(view(MONDAY, days, runs_per_week=4))
    assert plan[sunday].kind == "long"
    assert len(planned(plan)) == 4


def test_the_days_kept_are_the_days_run_then_the_long_run_and_the_sessions_then_the_habit():
    week = [MONDAY + timedelta(days=i) for i in range(7)]
    mon, tue, wed, thu, fri, sat, sun = week
    usual = dict.fromkeys(week, 1.0) | {sat: 0.0}

    assert suggest.running_days(4, [mon, tue], [sun, thu, fri], usual) == {mon, tue, sun, thu}
    assert suggest.running_days(2, [mon, tue, wed], [sun], usual) == {mon, tue}
    # Between days run as often, the one away from the days kept, then the earlier one.
    assert suggest.running_days(4, [], [sun], usual) == {sun, mon, wed, fri}
    assert suggest.running_days(5, [], [sun], usual) == {sun, mon, wed, fri, tue}


@pytest.mark.parametrize(
    "pinned",
    [
        {"moves": {"main": MONDAY + timedelta(days=3), "upkeep": MONDAY + timedelta(days=4)}},
        {"moves": {"main": MONDAY + timedelta(days=3)}, "preferred": {"threshold": 4}},
    ],
)
def test_a_session_on_a_day_past_the_number_set_is_not_placed_there(pinned):
    wednesday, friday = MONDAY + timedelta(days=2), MONDAY + timedelta(days=4)
    days = routine(MONDAY + timedelta(days=7))
    plan, _ = suggest.plan(view(wednesday, days, runs_per_week=4, **pinned))

    assert planned(plan) == [3, 6], "Monday and Tuesday run, then Thursday and the long run: four days"
    assert plan[friday].kind == "easy" and plan[friday].optional
    assert sessions(plan) == {3: "threshold"}


def test_a_set_number_of_days_already_run_leaves_nothing_more_to_plan():
    thursday = MONDAY + timedelta(days=3)
    days = routine(MONDAY + timedelta(days=7))
    plan, _ = suggest.plan(view(thursday, days, runs_per_week=3))

    assert planned(plan) == []
    assert not [s for s in plan.values() if s.kind == "long"]


def test_the_days_a_big_day_asks_for_stay_easy_with_every_day_set():
    days = routine(MONDAY)
    race = MONDAY - timedelta(days=1)
    days[race] = Day(race, 204.0, 202.0, 1200.0, 67.0, 204.0, 17.0, 17.0)
    plan, _ = suggest.plan(view(MONDAY, days, runs_per_week=7))

    owed = [plan[MONDAY + timedelta(days=i)] for i in range(3)]
    assert all(s.kind == "easy" and s.minutes <= suggest.GAP_EASY_MINUTES for s in owed)
    assert len(planned(plan)) == 7


def test_a_day_kept_but_not_run_is_not_made_up_later_in_the_week():
    thursday, saturday = MONDAY + timedelta(days=3), MONDAY + timedelta(days=5)
    plan, _ = suggest.plan(view(thursday, routine(MONDAY), runs_per_week=4))

    assert planned(plan) == [4, 6], "Sunday, Monday, Wednesday and Friday were kept: Monday and Wednesday are lost"
    assert plan[thursday].optional and plan[saturday].optional


def test_a_usual_day_left_out_by_the_number_set_is_not_called_rarely_run():
    plan, _ = suggest.plan(view(MONDAY, runs_per_week=3))

    tuesday = plan[MONDAY + timedelta(days=1)]
    assert tuesday.optional and tuesday.load == 0.0
    assert "rare_day" not in codes(tuesday)
    no_weekend = {d: x for d, x in routine(MONDAY).items() if d.weekday() != 6}
    assert "rare_day" in codes(suggest.plan(view(MONDAY, no_weekend))[0][MONDAY + timedelta(days=5)])


def test_a_return_from_a_stop_adds_no_day_past_the_number_set_and_keeps_the_days_kept_easy():
    tuesday, wednesday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=2)
    days = {d: x for d, x in routine(MONDAY).items() if (tuesday - d).days > 9}
    plan, week = suggest.plan(view(tuesday, days, runs_per_week=3))

    assert week["mode"] == "restart"
    assert plan[tuesday].optional, "Tuesday is not among Sunday, Monday and Wednesday"
    assert plan[wednesday].kind == "easy" and not plan[wednesday].optional
    assert plan[wednesday].minutes <= suggest.GAP_EASY_MINUTES
    assert set(planned(plan)) <= {2, 6}


@pytest.mark.parametrize(("n", "sunday_planned"), [(5, True), (4, False)])
def test_a_long_run_done_on_saturday_leaves_sunday_to_the_number_set(n, sunday_planned):
    sunday = MONDAY + timedelta(days=6)
    days = routine(MONDAY + timedelta(days=7))
    for weekday in (1, 3):
        days.pop(MONDAY + timedelta(days=weekday))
    saturday = MONDAY + timedelta(days=5)
    days[saturday] = Day(saturday, 100.0, 0.0, 0.0, LONG_KM * 5.2, 100.0, LONG_KM, LONG_KM, LONG_KM * 5.2)
    plan, _ = suggest.plan(view(sunday, days, runs_per_week=n))

    assert plan[sunday].kind == "easy"
    assert plan[sunday].optional is not sunday_planned


def test_a_declared_pause_suggests_nothing_whatever_the_number_set():
    pause = frozenset(MONDAY + timedelta(days=i) for i in range(7))
    plan, _ = suggest.plan(view(MONDAY, paused=pause, runs_per_week=5))

    assert {s.kind for s in plan.values()} == {"pause"}


def test_a_run_done_today_counts_among_the_days_set():
    friday = MONDAY + timedelta(days=4)
    days = routine(MONDAY + timedelta(days=7))
    plan, _ = suggest.plan(view(friday, days, runs_per_week=5, ran_today=days[friday]))

    assert [w for w in planned(plan) if w > 4] == [], "Monday to Friday run: five days"
    assert not [s for s in plan.values() if s.kind == "long"]


def after_today(p: dict, today: date) -> set[date]:
    """Days after today given a run rest would not do for."""
    return {d for d, s in p.items() if d > today and s.kind in ("easy", "quality", "long") and not s.optional}


def test_a_run_done_today_short_of_the_days_set_counts_once():
    wednesday = MONDAY + timedelta(days=2)
    days = {d: x for d, x in routine(MONDAY + timedelta(days=7)).items() if d.weekday() != 2}
    days[wednesday] = Day(wednesday, 45.0, 0.0, 0.0, 45.0, 45.0, 8.0, 8.0, 45.0)
    without, _ = suggest.plan(view(wednesday, days, runs_per_week=5))
    plan, _ = suggest.plan(view(wednesday, days, runs_per_week=5, ran_today=days[wednesday]))

    assert plan[wednesday] == without[wednesday]
    assert len({MONDAY, MONDAY + timedelta(days=1), wednesday} | after_today(plan, wednesday)) == 5


def test_a_run_done_today_leaves_today_as_it_was_suggested():
    thursday, friday = MONDAY + timedelta(days=3), MONDAY + timedelta(days=4)
    days = {d: x for d, x in routine(MONDAY + timedelta(days=7)).items() if d != MONDAY + timedelta(days=1)}
    without, _ = suggest.plan(view(thursday, days, runs_per_week=4))
    assert without[friday].kind == "quality", "Tuesday missed: Monday, Wednesday, Friday and Sunday are kept"
    plan, _ = suggest.plan(view(thursday, days, runs_per_week=4, ran_today=days[thursday]))

    assert (plan[thursday].kind, plan[thursday].reasons) == (without[thursday].kind, without[thursday].reasons)
    assert len({MONDAY, MONDAY + timedelta(days=2), thursday} | after_today(plan, thursday)) == 4


def test_a_ride_today_is_not_a_running_day():
    friday = MONDAY + timedelta(days=4)
    days = routine(MONDAY + timedelta(days=7))
    ride = Day(friday, 150.0, 60.0)
    assert not ride.ran
    without, _ = suggest.plan(view(friday, days, runs_per_week=5))

    assert suggest.plan(view(friday, days, runs_per_week=5, ran_today=ride))[0] == without


def test_a_session_moved_to_a_day_past_the_days_set_gives_no_reason_to_stay_easy():
    friday = MONDAY + timedelta(days=4)
    days = routine(MONDAY + timedelta(days=7))
    v = view(friday, days, runs_per_week=4, moves={"upkeep": friday}, ran_today=days[friday])
    plan, _ = suggest.plan(v)

    assert [s.day for s in plan.values() if "move_blocked" in codes(s)] == []


def test_a_run_recorded_today_reaches_the_days_set_through_the_page():
    friday = MONDAY + timedelta(days=4)
    runs = [
        (i, friday - timedelta(days=i), "running", 45.0)
        for i in range(0, 120)
        if (friday - timedelta(days=i)).weekday() != 5
    ]
    activities, parts = outings(*runs)
    comp = SimpleNamespace(markers=lambda d: QUIET, resting={}, hrv_values={})
    out = suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, friday, runs_per_week=5)[0]

    later = [d for d in out["days"] if d["day"] > friday.isoformat()]
    assert later and all(d["optional"] for d in later), "Monday to Friday run: five days"


# Fewer than four runs a week: the runners of the replay of 2026-12-10, through `build`, their level placed by
# the paces it is given.

BEGINNER = (35, 42, 38, 45, 40, 36, 44)


def runs(
    first: date, last: date, weekdays: tuple[int, ...], minutes: tuple[float, ...], pace: float = 390.0
) -> list[tuple[date, float, float]]:
    """A run on each of `weekdays` from `first` to the eve of `last`, lasting `minutes` in turn, at `pace` s/km."""
    days = [d for k in range((last - first).days) if (d := first + timedelta(days=k)).weekday() in weekdays]
    return [(d, minutes[i % len(minutes)], pace) for i, d in enumerate(days)]


def week_of(today: date, given: list[tuple[date, float, float]], **options) -> dict:
    """The suggestion of `today` for runs given as day, minutes and seconds per kilometre, none of them hard."""
    activities = [activity(d, i + 1, m, distance=m * 60 / pace * 1000) for i, (d, m, pace) in enumerate(given)]
    parts = {a.activity_id: {"load": a.minutes * 1.5, "high": 0.0, "fast_seconds": 0.0} for a in activities}
    comp = SimpleNamespace(markers=lambda d: QUIET, resting={}, hrv_values={})
    return suggest.build(comp, activities, parts, 300.0, 324.0, 0.06, today, **options)[0]


def runs_planned(days: list[dict]) -> list[tuple[int, str]]:
    """Weekday and kind of the days given a run rest would not do for."""
    return [(date.fromisoformat(d["day"]).weekday(), d["kind"]) for d in days if not d["optional"]]


def quality_days(days: list[dict]) -> list[dict]:
    return [d for d in days if d["kind"] == "quality"]


def test_two_runs_a_week_hold_one_session_no_longer_than_the_longest_run_of_the_month_and_an_easy_run():
    monday_ = date(2027, 1, 4)  # threshold block, second week: 3 x 10 min, 54 minutes in full
    out = week_of(monday_, runs(monday_ - timedelta(weeks=13), monday_, (1, 5), BEGINNER))

    assert runs_planned(out["days"]) == [(1, "quality"), (5, "easy")]
    (main,) = quality_days(out["days"])
    assert main["session"]["seconds"] <= suggest.LONG_STEP * max(BEGINNER) * 60


def test_one_run_a_week_holds_no_session_and_its_week_is_no_return_from_a_stop():
    today = date(2026, 12, 28)
    out = week_of(today, runs(today - timedelta(weeks=13), today, (2,), (40,)))

    assert out["week"]["mode"] == "normal"
    assert runs_planned(out["days"]) == [(2, "easy")]
    assert quality_days(out["ahead"]["next"]["days"]) == []


def test_three_usual_days_hold_one_session_and_keep_the_sunday_run_this_week_and_the_next():
    today = date(2026, 12, 28)
    out = week_of(today, runs(today - timedelta(weeks=26), today, (1, 3, 6), (40, 50, 60)))

    assert runs_planned(out["days"]) == [(1, "quality"), (3, "easy"), (6, "long")]
    assert len(quality_days(out["ahead"]["next"]["days"])) == 1


def test_a_new_account_gets_no_session_before_four_weeks_of_running_then_one_no_longer_than_its_runs():
    first, fourth, fifth = date(2026, 12, 28), date(2027, 1, 18), date(2027, 1, 25)

    assert quality_days(week_of(fourth, runs(first, fourth, (1, 3, 5), (35,)))["days"]) == []
    (main,) = quality_days(week_of(fifth, runs(first, fifth, (1, 3, 5), (35,)))["days"])
    assert main["session"]["seconds"] <= suggest.LONG_STEP * 35 * 60


def back_after_six_months(today: date) -> list[tuple[date, float, float]]:
    """Six months without running, then short runs again from December 29.

    Before: Tuesday, Thursday and Saturday from September to May, and a long run every other Sunday.
    """
    before = runs(date(2025, 9, 1), date(2026, 6, 1), (1, 3, 5), (45, 50, 40), pace=350.0)
    sundays_ = runs(date(2025, 9, 7), date(2026, 6, 1), (6,), (75,), pace=350.0)[1::2]
    return [*before, *sundays_, *runs(date(2026, 12, 29), today, (1, 3, 5), (25, 25, 30), pace=371.0)]


def test_a_return_after_six_months_gets_no_session_before_four_weeks_of_running_then_one_bounded_by_its_runs():
    fourth, fifth = date(2027, 1, 18), date(2027, 1, 25)

    assert quality_days(week_of(fourth, back_after_six_months(fourth))["days"]) == []
    (main,) = quality_days(week_of(fifth, back_after_six_months(fifth))["days"])
    assert main["session"]["seconds"] <= suggest.LONG_STEP * 30 * 60


def test_runs_on_tuesday_and_sunday_are_no_return_from_a_stop():
    today = date(2026, 12, 28)
    out = week_of(today, runs(today - timedelta(weeks=13), today, (1, 6), BEGINNER))

    assert out["week"]["mode"] == "normal"
    assert 0 not in dict(runs_planned(out["days"])), "Monday is never run"


def test_runs_on_tuesday_and_saturday_put_the_long_run_on_saturday_and_nothing_on_sunday():
    today = date(2026, 12, 28)
    out = week_of(today, runs(today - timedelta(weeks=13), today, (1, 5), (40, 60)))

    assert runs_planned(out["days"]) == [(1, "quality"), (5, "long")]


def test_three_runs_on_days_that_change_every_week_hold_one_session():
    today = date(2026, 12, 28)
    first = today - timedelta(weeks=13)
    given = [(first + timedelta(weeks=k, days=(k + shift) % 7), 45.0, 390.0) for k in range(13) for shift in (0, 2, 4)]
    out = week_of(today, sorted(given))

    assert len(quality_days(out["days"])) == 1


def test_two_running_days_set_keep_the_two_days_run():
    today = date(2026, 12, 28)
    out = week_of(today, runs(today - timedelta(weeks=13), today, (1, 3), BEGINNER), runs_per_week=2)

    assert runs_planned(out["days"]) == [(1, "quality"), (3, "easy")]


def test_two_running_days_set_keep_the_two_days_run_most_over_a_sunday_long_run_run_less():
    today = date(2026, 12, 28)
    first = today - timedelta(weeks=13)
    sundays = [(d, 60.0, 390.0) for d, _, _ in runs(first, today, (6,), (0,))[::2]]
    out = week_of(today, sorted(runs(first, today, (1, 3), (40,)) + sundays), runs_per_week=2)

    assert [weekday for weekday, _ in runs_planned(out["days"])] == [1, 3]


# Four runs a week or more: the plan is the one the engine gave before the rules for fewer, after a stop too.


@pytest.mark.parametrize(
    ("weekdays", "minutes", "planned"),
    [
        ((0, 2, 4, 6), (35, 45, 30, 70), [(0, "easy"), (2, "quality"), (4, "quality"), (6, "long")]),
        (
            (0, 1, 3, 4, 6),
            (35, 45, 30, 40, 70),
            [(0, "easy"), (1, "quality"), (3, "easy"), (4, "quality"), (6, "long")],
        ),
        (
            tuple(range(7)),
            (35, 45, 30, 40, 30, 35, 70),
            [(0, "easy"), (1, "quality"), (2, "easy"), (3, "easy"), (4, "quality"), (5, "easy"), (6, "long")],
        ),
    ],
    ids=["four", "five", "seven"],
)
def test_four_runs_or_more_back_from_three_weeks_without_running_keep_their_sessions(weekdays, minutes, planned):
    today = date(2026, 12, 28)
    back, stop = today - timedelta(weeks=1), today - timedelta(weeks=4)
    given = [
        (d, minutes[weekdays.index(d.weekday())], 330.0)
        for d, _, _ in runs(stop - timedelta(weeks=26), today, weekdays, (0,))
        if d < stop or d >= back
    ]
    out = week_of(today, given)

    assert out["week"]["mode"] == "restart"
    assert runs_planned(out["days"]) == planned
    assert [d["minutes"] for d in quality_days(out["days"])] == [45, 48], "30-minute runs do not shorten them"
    assert len(quality_days(out["ahead"]["next"]["days"])) == 2


def test_five_runs_back_from_eight_weeks_of_declared_pause_keep_two_sessions_once_the_return_is_over():
    today = date(2026, 12, 28)
    pause = frozenset(today - timedelta(days=k) for k in range(1, 57))
    weekdays, minutes = (0, 1, 3, 4, 6), (35, 45, 30, 40, 70)
    given = [
        (d, minutes[weekdays.index(d.weekday())], 330.0)
        for d, _, _ in runs(min(pause) - timedelta(weeks=26), min(pause), weekdays, (0,))
    ]
    out = week_of(today, given, paused=pause)

    assert out["week"]["mode"] == "restart"
    assert quality_days(out["days"]) == []
    for week in out["ahead"]["outline"]:
        assert [d["kind"] for d in week["days"]].count("quality") == 2, week["start"]


def test_five_runs_back_from_six_weeks_without_running_keep_two_sessions_in_the_weeks_ahead():
    today = date(2026, 12, 28)
    back, stop = today - timedelta(weeks=1), today - timedelta(weeks=7)
    weekdays, minutes = (0, 1, 3, 4, 6), (35, 45, 30, 40, 70)
    given = [
        (d, minutes[weekdays.index(d.weekday())], 330.0)
        for d, _, _ in runs(stop - timedelta(weeks=26), today, weekdays, (0,))
        if d < stop or d >= back
    ]
    out = week_of(today, given)

    assert out["week"]["mode"] == "restart"
    assert quality_days(out["days"]) == []
    assert [date.fromisoformat(d["day"]).weekday() for d in quality_days(out["ahead"]["next"]["days"])] == [1, 4]
    for week in out["ahead"]["outline"]:
        assert [d["kind"] for d in week["days"]].count("quality") == 2, week["start"]


def test_a_runner_who_runs_every_other_day_counts_four_and_keeps_two_sessions():
    today = date(2026, 12, 28)
    given = [(today - timedelta(days=k), 45.0, 330.0) for k in range(1, 26 * 7, 2)]
    out = week_of(today, sorted(given))

    assert [date.fromisoformat(d["day"]).weekday() for d in quality_days(out["days"])] == [1, 4]
    assert len(quality_days(out["ahead"]["next"]["days"])) == 2


def test_a_shortened_session_leaves_its_load_to_the_easy_runs():
    monday_ = date(2027, 1, 4)
    out = week_of(monday_, runs(monday_ - timedelta(weeks=13), monday_, (1, 3, 6), (40,)))

    (main,) = quality_days(out["days"])
    assert main["minutes"] <= suggest.LONG_STEP * 40
    assert out["week"]["projected"] == pytest.approx(out["week"]["target"]), "the easy runs fill the week to its target"
    assert all(d["minutes"] > 30 for d in out["days"] if d["kind"] == "easy" and not d["optional"])


MARATHON = suggest.Goal(date(2027, 2, 28), 42195.0, "marathon")  # specific weeks from 2026-12-14
PREDICTED = {
    name: {"seconds": seconds, "low": 0.97 * seconds, "high": 1.03 * seconds}
    for name, seconds in (("5k", 1800.0), ("10k", 3800.0), ("half", 8600.0), ("marathon", 18500.0))
}


def test_two_runs_a_week_toward_a_marathon_keep_the_race_pace_session_whole_and_hold_the_upkeep_to_their_runs():
    today = date(2026, 12, 28)
    out = week_of(today, runs(today - timedelta(weeks=13), today, (1, 3), (35,)), goal=MARATHON, races=PREDICTED)

    by_code = {r["code"]: d for d in quality_days(out["days"]) for r in d["reasons"]}
    assert by_code["goal_upkeep"]["session"]["seconds"] <= suggest.LONG_STEP * 35 * 60
    assert by_code["goal_main"]["session"]["type"] == "pace_marathon"
    assert by_code["goal_main"]["minutes"] > suggest.LONG_STEP * 35, "a session at race pace is not held to the runs"


def test_two_runs_a_week_toward_a_marathon_drop_the_upkeep_before_four_weeks_of_running_and_keep_the_race_pace():
    today = date(2026, 12, 28)
    out = week_of(today, runs(today - timedelta(weeks=3), today, (1, 3), (35,)), goal=MARATHON, races=PREDICTED)

    codes_ = [r["code"] for d in quality_days(out["days"]) for r in d["reasons"]]
    assert "goal_upkeep" not in codes_
    assert "goal_main" in codes_
