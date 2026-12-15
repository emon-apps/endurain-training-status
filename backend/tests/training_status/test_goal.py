"""A race goal: the countdown of phases toward its date, and what each phase does to the week."""

import itertools
import statistics
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta

import pytest

from modules.training_status import planned_run_utils, predict, service, suggest
from modules.training_status.suggest import Day, View

from . import frozen, histories
from .test_suggest import rides, routine, with_ride

RACE_WEEK = date(2027, 3, 1)  # a Monday
RACE = RACE_WEEK + timedelta(days=6)
RACES = {
    "5k": {"seconds": 1140.0, "low": 1110.0, "high": 1175.0},
    "10k": {"seconds": 2380.0, "low": 2320.0, "high": 2450.0},
    "half": {"seconds": 5300.0, "low": 5170.0, "high": 5450.0},
    "marathon": {"seconds": 11200.0, "low": 10900.0, "high": 11600.0},
}
# The level a trail is expected from, the one the half above shows.
LEVEL = predict.implied_level(21097.5 / 5300.0, 5300.0, predict.GAMMA_PRIOR[0])
EASY = {0: 35.0, 2: 45.0, 3: 30.0}  # weekday: minutes
LONG_KM = 15.0


def goal(kind: str, day: date = RACE, ascent_m: float = 0.0):
    metres = {"5k": 5000.0, "10k": 10000.0, "half": 21097.5, "marathon": 42195.0, "trail": 25000.0}[kind]
    return suggest.Goal(day, metres, kind, ascent_m)


def day_of(d: date, scale: float = 1.0) -> Day | None:
    """The same week every week, a run cut to `scale` of itself."""
    weekday = d.weekday()
    if weekday in EASY:
        m = EASY[weekday] * scale
        return Day(d, m * 1.3, 0.0, 0.0, m, m * 1.3, m / 5.5, m / 5.5, m)
    if weekday in (1, 4):
        minutes, km = 50.0 * scale, 10.0 * scale
        return Day(d, 100.0 * scale, 80.0 * scale, 0.0, minutes, 100.0 * scale, km, km, minutes)
    if weekday == 6:
        km = LONG_KM * scale
        return Day(d, 100.0 * scale, 0.0, 0.0, km * 5.2, 100.0 * scale, km, km, km * 5.2)
    return None


def steady(until: date, weeks: int = 30, scale: Callable[[date], float] = lambda d: 1.0) -> dict[date, Day]:
    out = {}
    for i in range(1, 7 * weeks + 1):
        d = until - timedelta(days=i)
        if (x := day_of(d, scale(d))) is not None:
            out[d] = x
    return out


def morning(today: date, race, days: dict[date, Day] | None = None, **more) -> View:
    days = routine(today) if days is None else {d: x for d, x in days.items() if d < today}
    return View(
        today,
        days,
        more.pop("signals", []),
        pace_60=232.0,
        pace_vo2max=(214.0, 205.0),
        goal=race,
        races=RACES,
        level=LEVEL,
        **more,
    )


def phase(today: date, race) -> str | None:
    c = suggest.countdown(View(today, {}, [], goal=race, races=RACES, level=LEVEL), suggest.monday(today))
    return None if c is None else c.phase


def codes(s) -> list[str]:
    return [r["code"] for r in s.reasons]


def shown(plan: dict) -> list[dict]:
    return [suggest.describe(s) for s in plan.values()]


def test_each_phase_of_the_countdown_to_a_10k():
    race = goal("10k")
    assert phase(RACE_WEEK - timedelta(weeks=8), race) == "general"
    assert phase(RACE_WEEK - timedelta(weeks=7), race) == "specific"
    assert phase(RACE_WEEK - timedelta(weeks=2), race) == "specific"
    assert phase(RACE_WEEK - timedelta(weeks=1), race) == "taper"
    assert phase(RACE_WEEK + timedelta(days=2), race) == "race"
    assert phase(RACE, race) == "race"
    assert [phase(RACE + timedelta(days=k), race) for k in range(1, 4)] == ["recovery"] * 3
    assert phase(RACE + timedelta(days=4), race) == "after"
    assert phase(RACE_WEEK + timedelta(weeks=suggest.USUAL_WEEKS + 1, days=-1), race) == "after"
    assert phase(RACE_WEEK + timedelta(weeks=suggest.USUAL_WEEKS + 1), race) is None


def test_a_marathon_lengthens_its_long_run_in_the_last_general_weeks():
    race = goal("marathon")
    first_specific = RACE_WEEK - timedelta(weeks=2 + suggest.SPECIFIC_WEEKS["marathon"])
    assert phase(first_specific, race) == "specific"
    assert phase(first_specific - timedelta(weeks=1), race) == "lead"
    assert phase(first_specific - timedelta(weeks=suggest.MARATHON_LONG_LEAD_WEEKS), race) == "lead"
    assert phase(first_specific - timedelta(weeks=suggest.MARATHON_LONG_LEAD_WEEKS + 1), race) == "general"


def test_a_goal_far_ahead_leaves_the_week_as_it_is():
    today = RACE_WEEK - timedelta(weeks=20)
    assert phase(today, goal("half")) == "general"
    plan, week = suggest.plan(morning(today, goal("half")))
    without, week_without = suggest.plan(morning(today, None))
    assert shown(plan) == shown(without)
    assert week == week_without


def test_a_goal_long_past_is_forgotten_and_the_cycle_comes_back():
    today = RACE_WEEK + timedelta(weeks=suggest.USUAL_WEEKS + 1)
    assert phase(today, goal("marathon")) is None
    plan, week = suggest.plan(morning(today, goal("marathon")))
    without, week_without = suggest.plan(morning(today, None))
    assert shown(plan) == shown(without)
    assert week == week_without


def test_after_the_recovery_the_sessions_are_the_calendar_blocks_again():
    today = RACE + timedelta(days=8)
    assert phase(today, goal("10k")) == "after"
    plan, week = suggest.plan(morning(today, goal("10k")))
    types = {s.session["type"] for s in plan.values() if s.kind == "quality"}
    assert types and types <= set(suggest.BLOCKS)
    assert week["block"] == suggest.block(suggest.monday(today))[0]


def test_a_goal_closer_than_its_taper_is_a_taper_alone():
    race = goal("marathon")
    entered = RACE - timedelta(days=suggest.TAPER_DAYS["marathon"] - 2)
    phases = {phase(entered + timedelta(days=k), race) for k in range((RACE - entered).days + 1)}
    assert phases == {"taper", "race"}
    _, week = suggest.plan(morning(entered, race))
    assert week["target_why"]["code"] == "taper"


MARATHON_SPECIFIC = RACE_WEEK - timedelta(weeks=2 + suggest.SPECIFIC_WEEKS["marathon"])
PROPOSED_S = 3600.0


def followed() -> dict[date, tuple[str, float]]:
    """A marathon preparation run in full: its main session proposed on the Tuesday of each specific week."""
    weeks = suggest.SPECIFIC_WEEKS["marathon"]
    return {MARATHON_SPECIFIC + timedelta(weeks=w, days=1): ("pace_marathon", PROPOSED_S) for w in range(weeks)}


def ran_for(d: date, minutes: float) -> Day:
    return Day(d, 0.0, 0.0, 0.0, minutes, 0.0, minutes / 6, minutes / 6, minutes)


def mains_run(weeks: list[int], first: date = MARATHON_SPECIFIC) -> tuple[dict[date, Day], dict]:
    """The marathon's main session proposed and run in full on the Wednesday of each week of `weeks`."""
    wednesdays = [first + timedelta(weeks=w, days=2) for w in weeks]
    return (
        {d: ran_for(d, PROPOSED_S / 60) for d in wednesdays},
        dict.fromkeys(wednesdays, ("pace_marathon", PROPOSED_S)),
    )


def countdown_of(today: date, race, days: dict[date, Day], recorded: dict) -> suggest.Countdown:
    c = suggest.countdown(morning(today, race, days, recorded_goal_mains=recorded), suggest.monday(today))
    assert c is not None
    return c


def main_of(today: date, race, days: dict[date, Day], recorded: dict) -> suggest.Reps | None:
    return suggest.goal_sessions(countdown_of(today, race, days, recorded))[0]


def test_a_marathon_set_late_starts_at_the_first_session_of_its_table():
    today = MARATHON_SPECIFIC + timedelta(weeks=5)
    assert phase(today, goal("marathon")) == "specific"
    assert main_of(today, goal("marathon"), {}, {}) == suggest.SPECIFIC_SESSIONS["marathon"][0]
    assert main_of(today, goal("marathon"), {}, {}) == suggest.Reps("pace_marathon", 2, 900, 120)


def test_each_main_session_run_moves_the_table_one_rank():
    days, recorded = mains_run([3, 4])
    today = MARATHON_SPECIFIC + timedelta(weeks=5)
    assert main_of(today, goal("marathon"), days, recorded) == suggest.Reps("pace_marathon", 2, 1200, 120)


def test_only_a_main_specific_session_of_today_s_table_mostly_run_is_a_step():
    today = MARATHON_SPECIFIC + timedelta(weeks=5)
    race = goal("marathon")
    wednesday = MARATHON_SPECIFIC + timedelta(weeks=2, days=2)
    background = steady(today)
    proposed = {wednesday: ("pace_marathon", PROPOSED_S)}

    def step(days: dict[date, Day], recorded: dict) -> int:
        return countdown_of(today, race, {**background, **days}, recorded).step

    not_run = {d: x for d, x in background.items() if d != wednesday}
    assert countdown_of(today, race, not_run, proposed).step == 0
    assert step({wednesday: ran_for(wednesday, 20.0)}, proposed) == 0
    assert step({wednesday: ran_for(wednesday, 0.75 * PROPOSED_S / 60)}, proposed) == 0
    assert any(d.hard for d in background.values() if MARATHON_SPECIFIC <= d.day < today)
    assert step({}, {}) == 0, "a session run on a day whose suggestion was no main specific one"
    assert step({wednesday: ran_for(wednesday, PROPOSED_S / 60)}, {wednesday: ("pace_10k", PROPOSED_S)}) == 0
    before = MARATHON_SPECIFIC - timedelta(days=5)
    assert step({before: ran_for(before, PROPOSED_S / 60)}, {before: ("pace_marathon", PROPOSED_S)}) == 0
    held = ran_for(wednesday, 0.85 * PROPOSED_S / 60)
    assert not held.hard
    assert step({wednesday: held}, proposed) == 1


def test_a_recorded_day_is_a_goal_main_only_when_its_main_reason_names_a_specific_week():
    day = {
        "kind": "quality",
        "session": {"type": "pace_marathon", "seconds": 3000},
        "reasons": [{"code": "goal_main", "phase": "specific"}],
    }
    assert suggest.recorded_goal_main(day) == ("pace_marathon", 3000.0)
    assert suggest.recorded_goal_main({**day, "reasons": [{"code": "goal_main", "phase": "taper"}]}) is None
    assert suggest.recorded_goal_main({**day, "reasons": [{"code": "goal_upkeep", "phase": "specific"}]}) is None
    split = [{"code": "goal_main", "phase": "taper"}, {"code": "moved", "phase": "specific"}]
    assert suggest.recorded_goal_main({**day, "reasons": split}) is None
    assert suggest.recorded_goal_main({**day, "session": None}) is None
    assert suggest.recorded_goal_main({"kind": "rest", "session": None, "reasons": None}) is None


def test_a_main_session_proposed_this_week_is_not_yet_a_step():
    race = goal("marathon")
    today = MARATHON_SPECIFIC + timedelta(weeks=2, days=3)
    days, recorded = mains_run([2])
    assert countdown_of(today, race, days, recorded).step == 0


def test_a_missed_main_session_is_proposed_again_and_a_week_is_one_step():
    race = goal("marathon")
    table = suggest.SPECIFIC_SESSIONS["marathon"]
    days, recorded = mains_run([0, 1])
    missed = MARATHON_SPECIFIC + timedelta(weeks=2, days=2)
    recorded[missed] = ("pace_marathon", PROPOSED_S)
    assert main_of(MARATHON_SPECIFIC + timedelta(weeks=2), race, days, recorded) == table[2]
    assert main_of(MARATHON_SPECIFIC + timedelta(weeks=3), race, days, recorded) == table[2]
    twice, recorded_twice = mains_run([0])
    friday = MARATHON_SPECIFIC + timedelta(days=4)
    twice[friday] = ran_for(friday, PROPOSED_S / 60)
    recorded_twice[friday] = ("pace_marathon", PROPOSED_S)
    assert countdown_of(MARATHON_SPECIFIC + timedelta(weeks=3), race, twice, recorded_twice).step == 1


@pytest.mark.parametrize(("weeks", "rank"), [([0, 1, 2], 2), ([], 0), (list(range(8)), -1)])
def test_the_taper_keeps_the_last_session_run_shortened(weeks, rank):
    race = goal("marathon")
    start = RACE_WEEK - timedelta(weeks=1)
    assert phase(start, race) == "taper"
    runs, recorded = mains_run(weeks)
    days = {**steady(start), **runs}
    kept = suggest.SPECIFIC_SESSIONS["marathon"][rank]
    assert main_of(start, race, days, recorded) == kept
    view = morning(start, race, days, recorded_goal_mains=recorded)
    c = suggest.countdown(view, start)
    assert c is not None
    plan, _ = suggest.plan(view)
    [(d, main)] = [(d, s.session) for d, s in plan.items() if s.kind == "quality" and s.session["main"]]
    assert (main["reps"], main["rep_seconds"]) == suggest.shrink(kept, c.share_of(d))[1:3]
    work = main["reps"] * main["rep_seconds"] + (main["reps"] - 1) * main["recovery_seconds"]
    assert work <= kept.reps * kept.seconds + (kept.reps - 1) * kept.recovery


@pytest.mark.parametrize(
    "race",
    [goal("5k"), goal("10k"), goal("half"), goal("marathon"), goal("trail", ascent_m=1200.0)],
    ids=["5k", "10k", "half", "marathon", "steep trail"],
)
def test_a_goal_set_in_time_and_followed_gets_the_sessions_of_the_calendar(race):
    first = suggest.countdown(View(RACE_WEEK, {}, [], goal=race, races=RACES, level=LEVEL), RACE_WEEK)
    assert first is not None
    table = suggest.UPHILL if race.kind == "trail" else suggest.SPECIFIC_SESSIONS[race.kind]
    days = steady(first.first_specific)
    recorded: dict[date, tuple[str, float]] = {}
    start = first.first_specific
    while start <= RACE_WEEK:
        view = morning(start, race, days, recorded_goal_mains=recorded)
        c = suggest.countdown(view, start)
        assert c is not None
        expected = table[min(c.index, len(table) - 1)] if c.phase == "specific" else table[-1]
        assert suggest.goal_sessions(c)[0] == expected, (start, c.phase, c.step)
        plan, _ = suggest.plan(view)
        [(d, main)] = [(d, s) for d, s in plan.items() if s.kind == "quality" and s.session["main"]]
        assert main.session["type"] == expected.type
        for k in range(7):
            x = start + timedelta(days=k)
            days[x] = ran_for(x, main.session["seconds"] / 60) if x == d else day_of(x) or Day(x)
        if {"code": "goal_main", "phase": "specific"} in main.reasons:
            recorded[d] = (main.session["type"], main.session["seconds"])
        start += timedelta(weeks=1)


def test_the_upkeep_in_turns_follows_the_calendar_and_a_rolling_trail_s_climbs_the_steps():
    first = RACE_WEEK - timedelta(weeks=1 + suggest.SPECIFIC_WEEKS["5k"])
    turns = suggest.SPECIFIC_UPKEEP["5k"]
    for week in range(4):
        c = countdown_of(first + timedelta(weeks=week), goal("5k"), {}, {})
        assert c.step == 0 and suggest.goal_sessions(c)[1] == turns[week % len(turns)]
    rolling = suggest.Goal(RACE, 18000.0, "trail", 300.0)
    c = countdown_of(RACE_WEEK - timedelta(weeks=3), rolling, {}, {})
    assert c.phase == "specific" and c.index == 4
    road = suggest.SPECIFIC_SESSIONS[c.road][0].type
    wednesdays = [c.first_specific + timedelta(weeks=w, days=2) for w in (0, 1)]
    days = {d: ran_for(d, PROPOSED_S / 60) for d in wednesdays}
    recorded = dict.fromkeys(wednesdays, (road, PROPOSED_S))
    assert (
        suggest.goal_sessions(countdown_of(RACE_WEEK - timedelta(weeks=3), rolling, days, recorded))[1]
        == (suggest.UPHILL[2])
    )
    taper = countdown_of(RACE_WEEK - timedelta(weeks=1), rolling, days, recorded)
    assert taper.phase == "taper" and suggest.goal_sessions(taper)[1] == suggest.UPHILL[1]
    assert suggest.goal_sessions(countdown_of(RACE_WEEK - timedelta(weeks=1), rolling, {}, {}))[1] == suggest.UPHILL[0]


def specific_weeks(today: date, race) -> tuple[int, int]:
    shown_goal = suggest.goal_of(View(today, {}, [], goal=race, races=RACES, level=LEVEL), "normal")
    assert shown_goal is not None
    return shown_goal["specific_weeks"], shown_goal["specific_weeks_left"]


def test_the_goal_says_how_many_specific_weeks_the_plan_gives_it_and_how_many_are_left():
    assert specific_weeks(RACE - timedelta(days=14), goal("marathon")) == (8, 0)
    first_specific = RACE_WEEK - timedelta(weeks=1 + suggest.SPECIFIC_WEEKS["10k"])
    assert phase(first_specific + timedelta(weeks=2), goal("10k")) == "specific"
    assert specific_weeks(first_specific + timedelta(weeks=2, days=3), goal("10k")) == (6, 4)
    assert specific_weeks(RACE - timedelta(days=120), goal("half")) == (8, 8)
    lead = RACE_WEEK - timedelta(weeks=2 + suggest.SPECIFIC_WEEKS["marathon"] + 1)
    assert phase(lead, goal("marathon")) == "lead"
    assert specific_weeks(lead, goal("marathon")) == (8, 8)
    assert specific_weeks(RACE + timedelta(days=1), goal("10k")) == (6, 0)


def test_a_trail_gets_the_specific_weeks_of_a_10k_or_of_a_long_race_by_its_expected_time():
    short = suggest.Goal(RACE, 12000.0, "trail", 100.0)
    long = goal("trail", ascent_m=1200.0)
    far = RACE_WEEK - timedelta(weeks=12)
    for race, weeks in ((short, 6), (long, 8)):
        c = suggest.countdown(View(far, {}, [], goal=race, races=RACES, level=LEVEL), far)
        assert c is not None and (c.expected_s < suggest.TRAIL_LONG_S) == (weeks == 6)
        assert specific_weeks(far, race) == (weeks, weeks)


def test_the_taper_falls_day_by_day_to_half_the_usual_volume_on_average():
    for n in suggest.TAPER_DAYS.values():
        shares = [suggest.taper_share(n, k) for k in range(n, 0, -1)]
        assert shares[0] < 1.0
        assert all(a > b for a, b in itertools.pairwise(shares))
        assert statistics.fmean(shares) == pytest.approx(suggest.TAPER_MEAN)


def test_each_week_of_a_marathon_taper_aims_lower_than_the_one_before():
    race = goal("marathon")
    targets = []
    for weeks in (3, 2, 1):
        start = RACE_WEEK - timedelta(weeks=weeks)
        view = morning(start, race, steady(start))
        target, why = suggest.week_target(view, start, suggest.countdown(view, start))
        targets.append(target / why["usual"])
    assert targets[0] > 1.0, "the week before the taper is a full one"
    assert targets[1] < 0.75
    assert targets[2] < 0.6 and targets[2] < targets[1]
    start = RACE_WEEK - timedelta(weeks=1)
    view = morning(start, race, steady(start))
    _, why = suggest.week_target(view, start, suggest.countdown(view, start))
    assert why["code"] == "taper" and why["was"] == "usual"


def test_the_sessions_of_a_taper_are_shorter_than_the_usual_slot():
    start = RACE_WEEK - timedelta(weeks=1)
    plan, week = suggest.plan(morning(start, goal("half")))
    quality = [s for s in plan.values() if s.kind == "quality"]
    assert len(quality) == 2
    assert all(s.minutes < suggest.SESSION_MINUTES for s in quality)
    assert week["target"] < 0.8 * week["target_why"]["usual"]


def test_a_marathon_long_run_grows_but_never_past_the_step_over_the_longest_of_the_month():
    race = goal("marathon")
    start = RACE_WEEK - timedelta(weeks=6)
    view = morning(start, race, steady(start))
    c = suggest.countdown(view, start)
    assert c is not None and c.phase == "specific"
    long_km, _, cap_km = suggest.long_run(view, start)
    longer = suggest.lengthened(view, start, c, long_km, cap_km)
    assert long_km < longer <= cap_km
    plan, week = suggest.plan(view)
    assert plan[start + timedelta(days=6)].kind == "long"
    assert week["long_km"] <= suggest.LONG_STEP * LONG_KM


def test_the_days_after_a_marathon_stay_easy_even_when_the_race_asked_for_little():
    race = goal("marathon")
    days = steady(RACE + timedelta(days=1))
    days[RACE] = Day(RACE, 140.0, 30.0, 0.0, 170.0, 140.0, 42.2, 42.2, 170.0)
    assert days[RACE].recover == 0, "the record alone would ask for no easy day"
    plan, week = suggest.plan(morning(RACE + timedelta(days=1), race, days))
    assert all(s.kind != "quality" for s in plan.values())
    assert all(codes(s)[0] == "after_race" for s in plan.values())
    assert plan[RACE + timedelta(days=7)].kind != "long"
    assert week["mode"] != "restart"


def test_the_return_after_the_race_starts_from_the_training_before_the_taper():
    # A week after `RACE`: neither Monday read after the race is the fourth of its block.
    race_day = RACE + timedelta(weeks=1)
    race = goal("marathon", race_day)
    first_taper_day = race_day - timedelta(days=suggest.TAPER_DAYS["marathon"])

    def ran(d: date) -> float:
        return 0.4 if first_taper_day <= d < race_day else 0.5 if race_day < d <= race_day + timedelta(days=7) else 1.0

    days = steady(race_day + timedelta(days=15), weeks=40, scale=ran)
    days[race_day] = Day(race_day, 450.0, 150.0, 0.0, 190.0, 450.0, 42.2, 42.2, 190.0)
    before = suggest.monday(race_day) - timedelta(weeks=5)
    full = sum(d.load for d in suggest.week_days(morning(race_day, race, days), before))
    for today in (race_day + timedelta(days=8), race_day + timedelta(days=15)):
        assert suggest.block(today)[1] != suggest.BLOCK_WEEKS - 1
        view = morning(today, race, days)
        target, why = suggest.week_target(view, today, suggest.countdown(view, today))
        assert target >= 0.95 * full, (today, why)


def test_the_specific_weeks_hold_race_pace_work_at_the_predicted_pace():
    race = goal("10k")
    today = RACE_WEEK - timedelta(weeks=5)
    plan, week = suggest.plan(morning(today, race))
    sessions = {s.session["type"]: s for s in plan.values() if s.kind == "quality"}
    assert set(sessions) == {"pace_10k", "vo2max"}
    main = sessions["pace_10k"]
    assert main.session["main"] and not sessions["vo2max"].session["main"]
    assert main.session["pace_slow"] == pytest.approx(RACES["10k"]["seconds"] / 10)
    assert main.session["pace_fast"] == pytest.approx(RACES["10k"]["low"] / 10)
    assert {"code": "goal_main", "phase": "specific"} in main.reasons
    assert week["block"] == suggest.block(today)[0]


def pace_days(plan: dict) -> list:
    return [s for s in plan.values() if s.kind == "quality" and s.session["type"].startswith("pace_")]


# Paces of the race-pace session as predicted today, slow and fast ends, s/km.
PREDICTED_PACE = {
    "5k": (RACES["5k"]["seconds"] / 5, RACES["5k"]["low"] / 5),
    "10k": (RACES["10k"]["seconds"] / 10, RACES["10k"]["low"] / 10),
    "half": (RACES["half"]["high"] / 21.0975, RACES["half"]["seconds"] / 21.0975),
}


@pytest.mark.parametrize("kind", ["5k", "10k", "half"])
@pytest.mark.parametrize(
    ("share", "capped"),
    [
        pytest.param(1.0, False, id="equal"),
        pytest.param(0.98, False, id="2-percent-faster"),
        pytest.param(0.96, True, id="4-percent-faster"),
        pytest.param(0.90, True, id="10-percent-faster"),
        pytest.param(1.10, False, id="10-percent-slower"),
    ],
)
def test_a_time_aimed_at_moves_the_race_pace_work_by_its_ratio_up_to_3_percent_faster(kind, share, capped):
    today = RACE_WEEK - timedelta(weeks=5)
    predicted = RACES[kind]["seconds"]
    target = round(predicted * share)
    ratio = 0.97 if capped else target / predicted
    plan, _ = suggest.plan(morning(today, replace(goal(kind), target_seconds=target)))
    automatic, _ = suggest.plan(morning(today, goal(kind)))
    (paced,) = pace_days(plan)
    (kept,) = pace_days(automatic)
    slow, fast = PREDICTED_PACE[kind]
    assert (kept.session["pace_slow"], kept.session["pace_fast"]) == pytest.approx((slow, fast))
    assert (paced.session["pace_slow"], paced.session["pace_fast"]) == pytest.approx((slow * ratio, fast * ratio))
    if share == 1.0:
        assert paced.session == kept.session and paced.reasons == kept.reasons
    capped_reasons = [r for r in paced.reasons if r["code"] == "goal_pace_capped"]
    if not capped:
        assert capped_reasons == []
        return
    metres = predict.RACE_DISTANCES[kind]
    assert capped_reasons == [
        {
            "code": "goal_pace_capped",
            "goal_pace_s_km": pytest.approx(target / metres * 1000),
            "kept_pace_s_km": pytest.approx(predicted / metres * 1000 * 0.97),
            "bound_share": 0.03,
        }
    ]
    assert codes(paced)[codes(paced).index("goal_main") + 1] == "goal_pace_capped"
    assert all(r["code"] != "goal_pace_capped" for s in plan.values() if s is not paced for r in s.reasons)


def test_a_trail_with_a_time_aimed_at_keeps_the_race_pace_of_the_prediction():
    today = RACE_WEEK - timedelta(weeks=5)
    trail = goal("trail", ascent_m=200.0)
    aimed = replace(trail, target_seconds=1000)
    assert suggest.plan(morning(today, aimed))[0] == suggest.plan(morning(today, trail))[0]


def test_the_watch_gets_the_race_pace_kept_by_the_bound():
    today = RACE_WEEK - timedelta(weeks=5)
    plan, _ = suggest.plan(morning(today, replace(goal("10k"), target_seconds=2142)))
    (paced,) = pace_days(plan)
    suggestion = {"day": paced.day.isoformat(), "days": [suggest.describe(s) for s in plan.values()]}
    run = planned_run_utils.planned_run(suggestion, paced.day, "en")
    assert run is not None
    rep = run.steps[1].steps[0]
    assert (rep.pace_slow, rep.pace_fast) == (231, 225)


def test_a_steep_trail_works_on_long_climbs():
    race = goal("trail", ascent_m=1200.0)
    today = RACE_WEEK - timedelta(weeks=5)
    plan, _ = suggest.plan(morning(today, race))
    quality = [s for s in plan.values() if s.kind == "quality"]
    assert [s.session["main"] for s in quality if s.session["type"] == "uphill_long"] == [True]
    taper, _ = suggest.plan(morning(RACE_WEEK - timedelta(weeks=1), race))
    assert phase(RACE_WEEK - timedelta(weeks=1), race) == "taper"
    assert sum(1 for s in taper.values() if s.kind == "quality" and s.session["main"]) == 1


def test_the_race_week_holds_one_session_three_to_five_days_before_and_the_race():
    race = goal("10k")
    plan, week = suggest.plan(morning(RACE_WEEK, race))
    quality = [d for d, s in plan.items() if s.kind == "quality"]
    assert len(quality) == 1 and 3 <= (RACE - quality[0]).days <= 5
    day = plan[RACE]
    assert day.kind == "race" and day.distance_km == 10.0 and day.session is None
    assert day.reasons == [{"code": "race", "kind": "10k"}]
    assert all(s.kind != "long" for s in plan.values())
    for k in (1, 2):
        assert plan[RACE - timedelta(days=k)].minutes <= suggest.RACE_EVE_MINUTES
    assert week["target"] > 0


def test_a_session_moved_onto_the_race_day_is_not_applied():
    plan, _ = suggest.plan(morning(RACE_WEEK, goal("10k"), moves={"main": RACE, "long": RACE}))
    assert plan[RACE].kind == "race"
    assert sum(1 for s in plan.values() if s.kind == "quality") == 1


def test_the_watch_gets_nothing_on_race_day_and_a_warm_up_does_not_mark_it_done():
    race = goal("10k")
    plan, _ = suggest.plan(morning(RACE - timedelta(days=1), race))
    suggestion = {"day": RACE.isoformat(), "days": [suggest.describe(s, None, race) for s in plan.values()]}
    assert planned_run_utils.planned_run(suggestion, RACE, "en") is None
    warm_up = Day(RACE, 20.0, 0.0, 0.0, 15.0, 20.0, 2.5, 2.5, 15.0)
    assert warm_up.ran
    assert not suggest.describe(plan[RACE], warm_up, race)["is_done"]
    raced = Day(RACE, 120.0, 60.0, 0.0, 40.0, 120.0, 10.1, 10.1, 55.0)
    assert suggest.describe(plan[RACE], raced, race)["is_done"]


def test_morning_signs_keep_a_specific_day_easy():
    today = RACE_WEEK - timedelta(weeks=5, days=-1)
    race = goal("10k")
    assert suggest.plan(morning(today, race))[0][today].kind == "quality"
    plan, _ = suggest.plan(morning(today, race, signals=["hrv_below"]))
    assert plan[today].kind == "easy" and codes(plan[today])[0] == "signals"


def test_ratings_do_not_move_the_doses_during_the_taper():
    from .test_suggest import rated

    start = RACE_WEEK - timedelta(weeks=1)
    days = rated(routine(start, weeks=44), low=4)
    assert suggest.rating_steps(morning(start, None, days))["hard"] == 1
    plan, _ = suggest.plan(morning(start, goal("half"), days))
    assert any(s.kind == "quality" for s in plan.values())
    assert not [c for s in plan.values() for c in codes(s) if c.startswith("rating_")]


def test_a_ride_in_the_taper_week_drops_no_run_it_would_not_have_dropped_without_it():
    start = RACE_WEEK - timedelta(weeks=1)
    for today in (start + timedelta(days=1), start + timedelta(days=2)):
        for days in (routine(today), weekly(today, {0: 20.0, 2: 20.0, 3: 20.0, 5: 20.0}, (1,))):
            ridden = days | {start: with_ride(days[start], rides((start, 100.0, 10.0))[start])}
            assert ridden[start].recover == 0
            plans = [suggest.plan(morning(today, goal("marathon"), x))[0] for x in (days, ridden)]
            rested = [{d for d, s in p.items() if codes(s) == ["taper_rest"]} for p in plans]
            assert rested[1] == rested[0], today


def test_a_taper_drops_an_easy_run_rather_than_keeping_it_at_its_minimum():
    start = RACE_WEEK - timedelta(weeks=1)
    view = morning(start, goal("marathon"))
    plan, week = suggest.plan(view)
    usual_plan, _ = suggest.plan(morning(start, None))

    rests = [s for s in plan.values() if s.kind == "rest"]
    assert rests and all(codes(s) == ["taper_rest"] for s in rests)
    assert suggest.TAPER_KEEP_RUNS == 0.80
    assert (outings(usual_plan), outings(plan)) == (6, 5), "one easy run of six goes, five are kept"
    assert sum(1 for s in plan.values() if s.kind == "quality") == sum(
        1 for s in usual_plan.values() if s.kind == "quality"
    )
    weeks = suggest.past_weeks(view, start, suggest.USUAL_WEEKS)
    assert week["projected"] <= statistics.median(sum(d.load for d in w) for w in weeks)
    assert week["projected_km"] <= statistics.median(sum(d.run_km for d in w) for w in weeks)


def test_the_taper_lasts_its_days_and_the_easy_days_after_the_race_their_count():
    days_before = {}
    for kind in ("5k", "10k", "half", "marathon"):
        c = suggest.countdown(View(RACE_WEEK, {}, [], goal=goal(kind), races=RACES, level=LEVEL), RACE_WEEK)
        assert c is not None
        days_before[kind] = (RACE - c.first_taper_day).days
    assert days_before == {"5k": 8, "10k": 8, "half": 12, "marathon": 19}
    assert phase(RACE + timedelta(days=10), goal("marathon")) == "recovery"
    assert phase(RACE + timedelta(days=11), goal("marathon")) == "after"
    assert phase(RACE + timedelta(days=3), goal("10k")) == "recovery"
    assert phase(RACE + timedelta(days=4), goal("10k")) == "after"


def test_the_eve_of_a_monday_marathon_holds_neither_a_long_run_nor_a_session():
    race = goal("marathon", day=RACE + timedelta(days=1))
    plan, _ = suggest.plan(morning(RACE_WEEK, race))
    for d in (RACE - timedelta(days=1), RACE):
        assert plan[d].kind not in ("quality", "long")
        assert plan[d].minutes <= 30
    assert sum(1 for s in plan.values() if s.kind == "quality") >= 1


def test_a_warm_up_of_several_outings_does_not_mark_a_5k_done():
    race = goal("5k")
    plan, _ = suggest.plan(morning(RACE - timedelta(days=1), race))
    warm_ups = Day(RACE, 30.0, 0.0, 0.0, 25.0, 30.0, 4.3, 2.2, 25.0)
    assert not suggest.describe(plan[RACE], warm_ups, race)["is_done"]
    raced = Day(RACE, 90.0, 40.0, 0.0, 20.0, 90.0, 7.2, 5.0, 40.0)
    assert suggest.describe(plan[RACE], raced, race)["is_done"]


def test_two_sessions_borrowing_the_same_preferred_day_both_take_place():
    today = RACE_WEEK - timedelta(weeks=7)
    plan, _ = suggest.plan(morning(today, goal("10k"), preferred={"vo2max": 1}))
    quality = {d: s for d, s in plan.items() if s.kind == "quality"}
    assert len(quality) == 2
    assert quality[today + timedelta(days=1)].session["type"] == "pace_10k"


def test_a_session_moved_outside_the_race_week_window_is_not_applied():
    for moved in (RACE_WEEK, RACE - timedelta(days=1)):
        plan, _ = suggest.plan(morning(RACE_WEEK, goal("10k"), moves={"main": moved}))
        assert plan[moved].kind != "quality"
        assert "move_blocked" in codes(plan[moved])
        assert [3 <= (RACE - d).days <= 5 for d, s in plan.items() if s.kind == "quality"] == [True]


def test_a_morning_sign_on_race_day_stays_among_its_reasons():
    plan, _ = suggest.plan(morning(RACE, goal("10k"), signals=["hrv_below"]))
    assert plan[RACE].kind == "race"
    assert codes(plan[RACE]) == ["signals", "race"]


def weekly(until: date, easy: dict[int, float], sessions: tuple[int, ...], weeks: int = 30) -> dict[date, Day]:
    """Short easy runs and sessions of 5 km, no long run: a week the taper minimums can hold above its usual."""
    out = {}
    for i in range(1, 7 * weeks + 1):
        d = until - timedelta(days=i)
        if d.weekday() in easy:
            m = easy[d.weekday()]
            out[d] = Day(d, m * 1.3, 0.0, 0.0, m, m * 1.3, m / 5.5, m / 5.5, m)
        elif d.weekday() in sessions:
            out[d] = Day(d, 100.0, 80.0, 0.0, 50.0, 100.0, 5.0, 5.0, 50.0)
    return out


def usual_week(view: View, start: date) -> tuple[float, float]:
    c = suggest.countdown(view, start)
    assert c is not None
    weeks = suggest.past_weeks(view, start, suggest.USUAL_WEEKS, c.excluded)
    return (
        statistics.median(sum(d.load for d in w) for w in weeks),
        statistics.median(sum(d.run_km for d in w) for w in weeks),
    )


def outings(p: dict) -> int:
    return sum(1 for s in p.values() if s.kind in ("easy", "quality", "long") and not s.optional)


def test_a_taper_week_goes_under_its_share_of_outings_when_that_brings_it_under_the_usual_week():
    start = RACE_WEEK - timedelta(weeks=1)
    days = weekly(start, {0: 20.0, 2: 20.0, 3: 20.0, 5: 20.0}, (1,))
    view = morning(start, goal("marathon"), days, recorded_goal_mains=followed())
    plan, week = suggest.plan(view)
    usual_plan, _ = suggest.plan(morning(start, None, days))
    assert (outings(usual_plan), outings(plan)) == (6, 3), "three outings of six, under the four of 80 %"
    assert sum(1 for s in plan.values() if s.kind == "quality") == 2
    assert sum(1 for s in plan.values() if codes(s) == ["taper_rest"]) == 3
    load, km = usual_week(view, start)
    assert week["projected"] <= load and week["projected_km"] <= km


def test_a_taper_week_keeps_its_outings_when_dropping_them_would_not_bring_it_under_the_usual_week():
    start = RACE_WEEK - timedelta(weeks=1)
    days = weekly(start, {3: 20.0}, (1, 4))
    view = morning(start, goal("marathon"), days, recorded_goal_mains=followed())
    plan, week = suggest.plan(view)
    assert outings(plan) == 3
    assert not [s for s in plan.values() if s.kind == "rest"]
    assert sum(1 for s in plan.values() if s.kind == "quality") == 2
    _, km = usual_week(view, start)
    assert week["projected_km"] > km, "the sessions alone hold the week over: the outings are kept"


def test_a_long_run_brought_down_in_a_taper_week_over_the_usual_one_lasts_its_kilometres_at_the_runner_s_pace():
    start = RACE_WEEK - timedelta(weeks=1)
    days = weekly(start, {}, (1, 4))
    for d in [d for d in days if d.weekday() in (1, 4)]:
        days[d] = replace(days[d], run_km=1.0, longest_km=1.0)
    for i in range(1, 7 * 30, 7):
        sunday = start - timedelta(days=i)
        days[sunday] = Day(sunday, 100.0, 0.0, 0.0, 60.0, 100.0, 10.0, 10.0, 60.0)
    view = morning(start, goal("marathon"), days, recorded_goal_mains=followed())
    plan, _ = suggest.plan(view)
    long = plan[start + timedelta(days=6)]
    assert long.kind == "long"
    assert long.distance_km < 0.4 * 10.0, "brought down from the taper's share of the long runs"
    assert long.minutes == pytest.approx(long.distance_km * 6.0)


def test_a_taper_keeps_its_share_of_the_running_days_set_not_of_the_usual_ones():
    start = RACE_WEEK - timedelta(weeks=1)
    plan, _ = suggest.plan(morning(start, goal("marathon"), runs_per_week=5))

    assert outings(plan) == 4, "four of five days, where the six usual days would keep five"
    assert sum(1 for s in plan.values() if codes(s) == ["taper_rest"]) == 1


@pytest.mark.parametrize("n", [3, 4])
def test_a_taper_never_plans_more_days_than_set(n):
    for start in (RACE_WEEK - timedelta(weeks=2), RACE_WEEK - timedelta(weeks=1), RACE_WEEK):
        plan, _ = suggest.plan(morning(start, goal("marathon"), runs_per_week=n))
        assert outings(plan) <= n, start


def test_a_saturday_race_counts_among_the_running_days_set():
    race = goal("10k", day=RACE - timedelta(days=1))
    plan, _ = suggest.plan(morning(RACE_WEEK, race, runs_per_week=3))

    runs = [d for d, s in plan.items() if s.kind in ("easy", "quality", "long", "race") and not s.optional]
    assert race.day in runs
    assert len(runs) <= 3


def test_the_status_hands_the_running_days_set_to_the_week():
    monday = histories.END
    runs = histories.until(histories.constant(race_days_ago=100), monday)
    health = histories.health(monday)

    usual = service.compute_status(runs, health, 190.0, "profile", "male", monday)[0]
    three = service.compute_status(runs, health, 190.0, "profile", "male", monday, runs_per_week=3)[0]

    def runs_planned(body: dict) -> int:
        return sum(1 for d in body["suggestion"]["days"] if d["kind"] != "rest" and not d["optional"])

    assert runs_planned(usual) != 3
    assert runs_planned(three) == 3


def race_time(g: dict | None) -> tuple[float | None, float | None, float | None]:
    assert g is not None
    return g["expected_seconds"], g["low_seconds"], g["high_seconds"]


def test_a_road_goal_shows_its_predicted_time_and_range():
    today = RACE_WEEK - timedelta(weeks=5)
    expected, low, high = race_time(suggest.goal_of(morning(today, goal("half")), "normal"))
    assert (expected, low, high) == (5300.0, 5170.0, 5450.0)
    assert low < expected < high


def test_a_marathon_goal_shows_the_marathon_prediction_and_its_range():
    today = RACE_WEEK - timedelta(weeks=5)
    assert race_time(suggest.goal_of(morning(today, goal("marathon")), "normal")) == (11200.0, 10900.0, 11600.0)


def test_a_trail_goal_shows_no_race_time_but_keeps_its_plan():
    today = RACE_WEEK - timedelta(weeks=5)
    view = morning(today, goal("trail", ascent_m=1200.0))
    shown_goal = suggest.goal_of(view, "normal")
    assert race_time(shown_goal) == (None, None, None)
    assert shown_goal is not None and shown_goal["phase"] == "specific"
    plan, _ = suggest.plan(morning(RACE_WEEK, goal("trail", ascent_m=1200.0)))
    assert plan[RACE].kind == "race" and plan[RACE].minutes > 0 and plan[RACE].load > 0


def test_without_a_goal_nothing_is_shown():
    assert suggest.goal_of(morning(RACE_WEEK - timedelta(weeks=5), None), "normal") is None


@pytest.mark.parametrize(
    "today",
    [
        pytest.param(RACE_WEEK - timedelta(weeks=20), id="general"),
        pytest.param(date(2027, 1, 31), id="specific-on-a-sunday"),
        pytest.param(date(2027, 2, 15), id="first-taper-monday"),
        pytest.param(RACE_WEEK - timedelta(weeks=1), id="taper"),
    ],
)
def test_the_time_shown_is_the_prediction_of_the_day_whatever_the_weeks_left(today):
    for kind in ("half", "marathon"):
        assert race_time(suggest.goal_of(morning(today, goal(kind)), "normal")) == tuple(RACES[kind].values()), kind


def test_a_target_time_is_shown_beside_the_prediction_until_the_race_day():
    target = replace(goal("half"), target_seconds=5400)
    for today in (RACE_WEEK - timedelta(weeks=5), RACE):
        shown = suggest.goal_of(morning(today, target), "normal")
        assert shown is not None and shown["target_seconds"] == 5400, today
        assert race_time(shown) == (5300.0, 5170.0, 5450.0), today
    after = suggest.goal_of(morning(RACE + timedelta(days=1), target), "normal")
    assert after is not None and after["target_seconds"] is None


def test_without_a_target_time_or_on_a_trail_none_is_shown():
    today = RACE_WEEK - timedelta(weeks=5)
    automatic = suggest.goal_of(morning(today, goal("half")), "normal")
    trail = suggest.goal_of(morning(today, replace(goal("trail", ascent_m=500.0), target_seconds=9000)), "normal")
    assert automatic is not None and automatic["target_seconds"] is None
    assert trail is not None and trail["target_seconds"] is None


def test_the_goal_shown_on_the_race_eve_is_in_its_race_phase():
    shown_goal = suggest.goal_of(morning(RACE - timedelta(days=1), goal("10k")), "normal")
    assert shown_goal is not None and shown_goal["phase"] == "race"


def test_the_race_day_keeps_its_time_and_a_race_run_shows_none():
    assert race_time(suggest.goal_of(morning(RACE, goal("10k")), "normal")) == (2380.0, 2320.0, 2450.0)
    for days_after, shown_phase in ((1, "recovery"), (8, "after")):
        shown_goal = suggest.goal_of(morning(RACE + timedelta(days=days_after), goal("10k")), "normal")
        assert race_time(shown_goal) == (None, None, None)
        assert shown_goal is not None and shown_goal["phase"] == shown_phase


def passages(g: dict | None) -> tuple[int | None, list[tuple[float, int]]]:
    assert g is not None
    return g["pace"], [(p["km"], p["seconds"]) for p in g["passages"]]


def test_a_road_goal_shows_the_even_pace_of_its_predicted_time_and_the_splits_at_that_pace():
    today = RACE_WEEK - timedelta(weeks=3)
    assert passages(suggest.goal_of(morning(today, goal("half")), "normal")) == (
        251,
        [(5.0, 1255), (10.0, 2510), (15.0, 3765), (20.0, 5020)],
    )
    assert passages(suggest.goal_of(morning(today, goal("5k")), "normal")) == (
        228,
        [(1.0, 228), (2.0, 456), (3.0, 684), (4.0, 912)],
    )
    assert passages(suggest.goal_of(morning(today, goal("10k")), "normal")) == (
        238,
        [(2.0, 476), (4.0, 952), (5.0, 1190), (6.0, 1428), (8.0, 1904)],
    )
    assert passages(suggest.goal_of(morning(today, goal("marathon")), "normal")) == (
        265,
        [
            (5.0, 1325),
            (10.0, 2650),
            (15.0, 3975),
            (20.0, 5300),
            (21.0975, 5591),
            (25.0, 6625),
            (30.0, 7950),
            (35.0, 9275),
            (40.0, 10600),
        ],
    )


def test_each_split_is_the_whole_second_nearest_the_pace_times_its_distance():
    for kind, seconds in RACES.items():
        pace, marks = suggest.race_splits(kind, seconds["seconds"], None)
        assert pace is not None and marks
        assert all(m["seconds"] == round(pace * m["km"]) for m in marks), kind


def test_a_time_aimed_at_sets_the_pace_and_the_splits_even_past_the_bound_of_the_training_paces():
    today = RACE_WEEK - timedelta(weeks=3)
    faster = replace(goal("half"), target_seconds=4770)  # 10 % under the 5300 s predicted
    assert passages(suggest.goal_of(morning(today, faster), "normal")) == (
        226,
        [(5.0, 1130), (10.0, 2260), (15.0, 3390), (20.0, 4520)],
    )
    assert suggest.race_splits("10k", None, 2400) == (
        240,
        [
            {"km": 2.0, "seconds": 480},
            {"km": 4.0, "seconds": 960},
            {"km": 5.0, "seconds": 1200},
            {"km": 6.0, "seconds": 1440},
            {"km": 8.0, "seconds": 1920},
        ],
    )


def test_no_pace_nor_split_without_a_time_for_a_trail_or_once_the_race_is_past():
    assert suggest.race_splits("10k", None, None) == (None, [])
    today = RACE_WEEK - timedelta(weeks=3)
    trail = suggest.Goal(RACE, 25000.0, "trail", 300.0, target_seconds=9000)
    assert passages(suggest.goal_of(morning(today, trail), "normal")) == (None, [])
    assert passages(suggest.goal_of(morning(RACE, goal("10k")), "normal"))[0] == 238
    aimed = replace(goal("10k"), target_seconds=2300)
    assert passages(suggest.goal_of(morning(RACE + timedelta(days=1), aimed), "normal")) == (None, [])


def test_the_climbs_beside_a_rolling_trail_are_its_upkeep_session():
    race = suggest.Goal(RACE, 18000.0, "trail", 300.0)
    for today in (RACE_WEEK - timedelta(weeks=5), RACE_WEEK - timedelta(weeks=1)):
        plan, _ = suggest.plan(morning(today, race))
        sessions = {s.session["type"]: s for s in plan.values() if s.kind == "quality"}
        assert set(sessions) == {"pace_half", "uphill_long"}, today
        assert sessions["pace_half"].session["main"]
        assert not sessions["uphill_long"].session["main"]
        assert codes(sessions["uphill_long"])[0] == "goal_upkeep"


def test_a_goal_moved_follows_its_new_date_from_the_next_morning():
    today = RACE_WEEK - timedelta(weeks=1)
    assert phase(today, goal("half")) == "taper"
    later = goal("half", day=RACE + timedelta(weeks=3))
    plan, week = suggest.plan(morning(today, later))
    assert phase(today, later) == "specific"
    assert week["target_why"]["code"] != "taper"
    quality = [s for s in plan.values() if s.kind == "quality"]
    assert len(quality) == 2 and all(s.minutes >= suggest.SESSION_MINUTES for s in quality)
    assert all(codes(s)[0] in ("goal_main", "goal_upkeep") and s.reasons[0]["phase"] == "specific" for s in quality)
    sooner = goal("half", day=today + timedelta(days=6))
    plan, _ = suggest.plan(morning(today, sooner))
    assert plan[sooner.day].kind == "race"


def test_a_pause_comes_before_the_goal_in_the_specific_weeks_and_in_the_taper():
    for today in (RACE_WEEK - timedelta(weeks=4), RACE_WEEK - timedelta(weeks=1)):
        paused = frozenset(today + timedelta(days=k) for k in range(-2, 3))
        plan, _ = suggest.plan(morning(today, goal("half"), paused=paused))
        assert {s.kind for s in plan.values()} == {"pause"}, today


def test_a_stop_just_before_the_taper_is_come_back_from_gently():
    start = RACE_WEEK - timedelta(weeks=1)
    assert phase(start, goal("half")) == "taper"
    days = {d: x for d, x in steady(start).items() if d <= start - timedelta(days=7)}
    plan, _ = suggest.plan(morning(start, goal("half"), days))
    for d in (start, start + timedelta(days=1)):
        assert plan[d].kind == "easy" and codes(plan[d])[0] == "restart"
        assert plan[d].minutes <= suggest.GAP_EASY_MINUTES
    assert any(s.kind == "quality" for s in plan.values())


def test_morning_signs_keep_a_taper_day_easy():
    today = RACE_WEEK - timedelta(weeks=1, days=-1)
    race = goal("half")
    assert phase(today, race) == "taper"
    assert suggest.plan(morning(today, race))[0][today].kind == "quality"
    plan, _ = suggest.plan(morning(today, race, signals=["hrv_below"]))
    assert plan[today].kind == "easy" and codes(plan[today])[0] == "signals"


def test_a_race_not_run_leaves_its_easy_days_then_the_cycle_comes_back():
    race = goal("10k")
    days = steady(RACE + timedelta(days=4))
    del days[RACE]
    plan, _ = suggest.plan(morning(RACE + timedelta(days=1), race, days))
    for k in range(1, 4):
        assert codes(plan[RACE + timedelta(days=k)])[0] == "after_race"
    today = RACE + timedelta(days=4)
    assert phase(today, race) == "after"
    plan, week = suggest.plan(morning(today, race, days))
    assert week["target_why"]["code"] != "taper"
    types = {s.session["type"] for s in plan.values() if s.kind == "quality"}
    assert types and types <= set(suggest.BLOCKS)


def test_the_time_shown_is_read_again_each_week_from_the_level_of_the_day():
    race = goal("half")
    today = RACE_WEEK - timedelta(weeks=5)
    assert race_time(suggest.goal_of(morning(today, race), "normal")) == (5300.0, 5170.0, 5450.0)
    slower = {k: {x: v * 1.02 for x, v in r.items()} for k, r in RACES.items()}
    later = race_time(suggest.goal_of(replace(morning(today + timedelta(weeks=1), race), races=slower), "normal"))
    assert later == tuple(slower["half"].values())


def outside_the_plan(body: dict) -> dict:
    """The status less the suggestion and the planning, the two the race reshapes."""
    return frozen.as_json({k: v for k, v in body.items() if k not in ("suggestion", "planning")})


# A race week holds its race-pace session alone: no threshold or VO2max session to read a training pace on.
@pytest.mark.parametrize(
    ("kind", "days_ahead", "training_sessions"),
    [("marathon", 45, True), ("half", 10, True), ("10k", 6, False), ("half", -2, True)],
)
def test_a_goal_without_a_time_aimed_at_moves_neither_the_level_nor_the_predictions_nor_the_training_paces(
    kind, days_ahead, training_sessions
):
    day = histories.END
    metres = {"10k": 10000.0, "half": 21097.5, "marathon": 42195.0}[kind]
    race = suggest.Goal(day + timedelta(days=days_ahead), metres, kind)
    activities = histories.until(histories.constant(race_days_ago=100), day)
    nights = histories.health(day)
    with_goal, _, _ = service.compute_status(activities, nights, 190.0, "profile", "male", day, goal=race)
    without, _, _ = service.compute_status(activities, nights, 190.0, "profile", "male", day)
    assert outside_the_plan(with_goal) == outside_the_plan(without)
    paces = without["suggestion"]["paces"]
    assert with_goal["suggestion"]["paces"] == paces
    training = {"threshold": (paces["threshold"],) * 2, "vo2max": (paces["vo2max_slow"], paces["vo2max_fast"])}
    checked = 0
    for d in with_goal["suggestion"]["days"]:
        if d["kind"] == "quality" and (kept := training.get(d["session"]["type"])) is not None:
            assert (d["session"]["pace_slow"], d["session"]["pace_fast"]) == kept
            checked += 1
    assert (checked > 0) == training_sessions


# Kilometres are read off the session pace, so a faster race pace makes its session, its week and the long run
# projected from that week a little longer in kilometres; minutes and loads do not move, but in a taper.
KM_FIGURES = frozenset({"km", "projected_km", "long_km", "cap_km", "recent_km", "planned_km"})


def without_km(x):
    if isinstance(x, dict):
        return {k: without_km(v) for k, v in x.items() if k not in KM_FIGURES}
    if isinstance(x, list):
        return [without_km(v) for v in x]
    return x


def without_the_race_pace(suggestion: dict) -> dict:
    """The suggestion less what a time aimed at may move: race-pace paces, their reasons, the time, its splits, km."""
    out = frozen.as_json(suggestion)
    for days in (out["days"], (out["ahead"]["next"] or {}).get("days", [])):
        for d in days:
            if d["kind"] == "quality" and d["session"]["type"].startswith("pace_"):
                d["session"]["pace_slow"] = d["session"]["pace_fast"] = None
                d["reasons"] = [r for r in d["reasons"] if r["code"] != "goal_pace_capped"]
    if out.get("goal"):
        out["goal"]["target_seconds"] = out["goal"]["pace"] = None
        out["goal"]["passages"] = []
    return without_km(out)


# 48 days: at 43, 45 and 46 an easy day and a rest day swap weeks ahead, finding temps-vise-deplace-jour-facile.
@pytest.mark.parametrize(("kind", "days_ahead"), [("marathon", 48), ("half", 10), ("10k", 6), ("half", -2)])
def test_a_time_aimed_at_moves_only_the_paces_of_the_race_pace_sessions(kind, days_ahead):
    day = histories.END
    metres = {"10k": 10000.0, "half": 21097.5, "marathon": 42195.0}[kind]
    automatic = suggest.Goal(day + timedelta(days=days_ahead), metres, kind)
    activities = histories.until(histories.constant(race_days_ago=100), day)
    nights = histories.health(day)
    without, _, _ = service.compute_status(activities, nights, 190.0, "profile", "male", day, goal=automatic)
    target = round(without["predictions"]["races"][kind]["seconds"] * 0.9)
    aimed = replace(automatic, target_seconds=target)
    with_time, _, _ = service.compute_status(activities, nights, 190.0, "profile", "male", day, goal=aimed)
    assert outside_the_plan(with_time) == outside_the_plan(without)
    assert without_the_race_pace(with_time["suggestion"]) == without_the_race_pace(without["suggestion"])

    # The taper drops easy runs by the week's kilometres, so the loads of its weeks, the one it starts in included,
    # follow the time aimed at.
    def planning(body: dict) -> list:
        weeks = body["planning"]["weeks"]
        tapered = [any(w["phase"] in ("taper", "race") for w in weeks[i : i + 2]) for i in range(len(weeks))]
        return [
            {k: v for k, v in without_km(w).items() if k != "planned_load" or not taper}
            for w, taper in zip(weeks, tapered, strict=True)
        ]

    found = frozen.differences(planning(without), planning(with_time))
    assert not found, "\n".join(found[:40])
    moved = [
        (a["session"]["pace_slow"], b["session"]["pace_slow"])
        for a, b in zip(with_time["suggestion"]["days"], without["suggestion"]["days"], strict=True)
        if a["kind"] == "quality" and a["session"]["type"].startswith("pace_")
    ]
    assert all(a == pytest.approx(b * 0.97) for a, b in moved)
    assert moved or days_ahead < 0, "a week before its race holds its race-pace session"
    if days_ahead > 0:
        assert with_time["suggestion"]["goal"]["target_seconds"] == target


def test_a_marathon_aimed_at_its_time_with_a_full_preparation_is_held_3_percent_under_today_s_prediction():
    day = histories.END
    race = suggest.Goal(day + timedelta(days=45), 42195.0, "marathon")
    activities = histories.until(histories.constant(race_days_ago=100), day)
    automatic, _, _ = service.compute_status(activities, [], 190.0, "profile", "male", day, goal=race)
    marathon = automatic["predictions"]["races"]["marathon"]
    full = round(automatic["predictions"]["marathon"]["parts"]["own"])
    assert full / marathon["seconds"] < 0.97, "the missing preparation costs more than the bound"
    body, _, _ = service.compute_status(
        activities, [], 190.0, "profile", "male", day, goal=replace(race, target_seconds=full)
    )
    km = predict.RACE_DISTANCES["marathon"] / 1000
    days = [d for d in body["suggestion"]["days"] if d["kind"] == "quality" and d["session"]["type"] == "pace_marathon"]
    assert days, "the specific week holds its marathon-pace session"
    for d in days:
        expected = (marathon["high"] / km * 0.97, marathon["seconds"] / km * 0.97)
        assert (d["session"]["pace_slow"], d["session"]["pace_fast"]) == pytest.approx(expected)
        assert {
            "code": "goal_pace_capped",
            "goal_pace_s_km": pytest.approx(full / km),
            "kept_pace_s_km": pytest.approx(marathon["seconds"] / km * 0.97),
            "bound_share": 0.03,
        } in d["reasons"]


def test_a_low_volume_marathon_without_hrv_keeps_its_cost_and_its_plan():
    day = histories.END
    race = suggest.Goal(day + timedelta(days=45), 42195.0, "marathon")
    activities = histories.until(histories.constant(race_days_ago=100), day)
    body, _, _ = service.compute_status(activities, [], 190.0, "profile", "male", day, goal=race)
    assert body["predictions"]["marathon"]["cost"] > 0, "a low weekly volume costs time on a marathon"
    marathon = body["predictions"]["races"]["marathon"]
    assert body["suggestion"]["goal"]["phase"] == "specific" and body["suggestion"]["signals"] == []
    days = body["suggestion"]["days"]
    paced = [d["session"] for d in days if d["kind"] == "quality" and d["session"]["type"] == "pace_marathon"]
    assert paced, "the specific week holds its marathon-pace session"
    km = predict.RACE_DISTANCES["marathon"] / 1000
    for x in paced:
        assert (x["pace_slow"], x["pace_fast"]) == pytest.approx((marathon["high"] / km, marathon["seconds"] / km))


@pytest.mark.parametrize(("weeks", "expected"), [(0, "specific"), (1, "taper"), (2, "race")])
def test_a_goal_week_in_a_hills_block_is_the_same_with_a_long_end_profile(weeks, expected):
    race = goal("10k", RACE + timedelta(weeks=2))
    today = RACE_WEEK + timedelta(weeks=weeks)
    assert phase(today, race) == expected
    assert suggest.block(today)[0] == "hills"
    strong = suggest.plan(morning(today, race, long_end_strong=True))
    assert strong == suggest.plan(morning(today, race))
    assert not any(r["code"] == "profile_upkeep" for s in strong[0].values() for r in s.reasons)


def test_the_general_weeks_of_a_goal_far_ahead_follow_the_long_end_profile():
    today = RACE_WEEK - timedelta(weeks=13)
    race = goal("half")
    assert phase(today, race) == "general"
    assert suggest.block(today)[0] == "hills"
    plan, _ = suggest.plan(morning(today, race, long_end_strong=True))
    types = {s.session["type"] for s in plan.values() if s.kind == "quality"}
    assert types == {"hills", "vo2max"}
    assert any(r["code"] == "profile_upkeep" for s in plan.values() for r in s.reasons)
