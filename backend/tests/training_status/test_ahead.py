"""The weeks ahead: what each Monday would be given if every day before it were run as proposed."""

import itertools
import statistics
from dataclasses import is_dataclass, replace
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

import modules.training_status.schema as ts_schema
from modules.training_status import ahead, suggest
from modules.training_status.suggest import Day, Suggestion, View

from .test_goal import MARATHON_SPECIFIC, PROPOSED_S, goal, mains_run, morning, steady
from .test_suggest import MONDAY, QUIET, outings, routine, view

Week = tuple[dict[date, Suggestion], dict[str, Any]]
SUNDAY = MONDAY + timedelta(days=6)
# Every input that belongs to this morning or this week only; the move points into next week so that a leak shows.
SIGNS = {
    "signals": ["hrv_below"],
    "held": ["unusual_night"],
    "monday_signals": ["sleep_below_usual"],
    "moves": {"main": SUNDAY + timedelta(days=3)},
}


def projected(v: View, ran: Day | None = None) -> list[Week]:
    return ahead.project(v, suggest.plan(v)[0], ran, ahead.AHEAD_WEEKS)


def mornings(v: View, ran: Day | None = None) -> list[tuple[View, Week]]:
    """
    Each morning from `v` to the last Sunday projected, planned by `plan` itself, each day run as that morning
    proposed it, its suggestion recorded as the scheduled pass does. Later mornings have no sign; this week's
    moves and Monday signs end with it.
    """
    start = suggest.monday(v.day)
    end = start + timedelta(weeks=ahead.AHEAD_WEEKS + 1)
    days = dict(v.days)
    roles = dict(v.recorded_roles)
    out = []
    m = v
    while m.day < end:
        p = suggest.plan(m)
        out.append((m, p))
        days[m.day] = ran if m.day == v.day and ran is not None and ran.ran else ahead.as_done(p[0][m.day])
        if (role := suggest.recorded_role(suggest.describe(p[0][m.day]))) is not None:
            roles[m.day] = role
        d = m.day + timedelta(days=1)
        same = suggest.monday(d) == start
        m = replace(
            v,
            day=d,
            days=dict(days),
            signals=[],
            held=[],
            monday_signals=v.monday_signals if same else [],
            moves=v.moves if same else {},
            recorded_roles=dict(roles),
        )
    return out


def reached(v: View, ran: Day | None = None) -> list[Week]:
    return [p for m, p in mornings(v, ran) if m.day.weekday() == 0 and m.day != v.day]


def flat(x: Any, path: tuple = ()) -> dict[tuple, Any]:
    """Every leaf of nested suggestions, days, dicts and lists, by its path, for `pytest.approx`."""
    if isinstance(x, dict):
        items: Any = x.items()
    elif isinstance(x, list | tuple):
        items = enumerate(x)
    elif is_dataclass(x) and not isinstance(x, type):
        items = vars(x).items()
    else:
        return {path: x}
    out: dict[tuple, Any] = {}
    for k, value in items:
        out |= flat(value, (*path, k))
    return out


def assert_same(a: Any, b: Any, where: Any = None) -> None:
    # Mid-week `plan` shares the budget left over the easy runs left: equal, not to the last bit.
    fa, fb = flat(a), flat(b)
    numbers = {k for k, value in fb.items() if isinstance(value, float)}
    assert {k: v for k, v in fa.items() if k not in numbers} == {k: v for k, v in fb.items() if k not in numbers}, where
    assert {k: fa.get(k) for k in numbers} == pytest.approx({k: fb[k] for k in numbers}, rel=1e-9, abs=1e-9), where


def run_of(s: Suggestion) -> dict[str, Any]:
    """What a day asks to be run, without the reasons a later morning words differently."""
    return {k: getattr(s, k) for k in ("kind", "optional", "minutes", "load", "km", "distance_km", "session")}


def codes(s: Suggestion) -> list[str]:
    return [r["code"] for r in s.reasons]


def all_days(weeks: list[Week]) -> list[Suggestion]:
    return [s for days, _ in weeks for s in days.values()]


@pytest.mark.parametrize("today", [MONDAY, MONDAY + timedelta(days=3)])
def test_each_monday_reached_by_running_every_day_as_proposed_is_the_week_projected(today):
    v = view(today)
    weeks = projected(v)
    lived = reached(v)
    assert [info["start"] for _, info in weeks] == [info["start"] for _, info in lived]
    assert_same(weeks, lived)


def test_this_mornings_signs_and_this_weeks_moves_do_not_reach_the_weeks_ahead():
    v = view(SUNDAY, **SIGNS)
    assert len(projected(v)) == ahead.AHEAD_WEEKS
    assert_same(projected(v), reached(v))
    long_run = Day(SUNDAY, 100.0, 0.0, 0.0, 80.0, 100.0, 15.0, 15.0, 80.0)
    assert_same(projected(v, long_run), projected(view(SUNDAY), long_run))


@pytest.mark.parametrize("today", [MONDAY, MONDAY + timedelta(days=3)])
def test_a_day_run_as_proposed_leaves_the_rest_of_its_week_as_it_was(today):
    for (m, (before, _)), (_, (after, _)) in itertools.pairwise(mornings(view(today))):
        rest = [d for d in before if d > m.day]
        assert_same({d: run_of(after[d]) for d in rest}, {d: run_of(before[d]) for d in rest}, m.day)


@pytest.mark.parametrize("n", [3, 4, 5, 7])
def test_the_running_days_set_hold_in_every_week_projected_and_as_each_day_is_run(n):
    v = view(MONDAY, runs_per_week=n)
    weeks = projected(v)
    assert len(weeks) == ahead.AHEAD_WEEKS
    for days, info in weeks:
        planned = [s for s in days.values() if s.kind in ("easy", "quality", "long") and not s.optional]
        assert len(planned) == n, info["start"]
    for (m, (before, _)), (_, (after, _)) in itertools.pairwise(mornings(v)):
        rest = [d for d in before if d > m.day]
        assert_same({d: run_of(after[d]) for d in rest}, {d: run_of(before[d]) for d in rest}, m.day)


@pytest.mark.parametrize("today", [MONDAY + timedelta(days=k) for k in range(7)])
def test_a_regular_history_projects_no_return_from_a_stop(today):
    weeks = projected(view(today))
    assert len(weeks) == ahead.AHEAD_WEEKS
    assert [info["mode"] for _, info in weeks if info["mode"] == "restart"] == []


@pytest.mark.parametrize("today", [MONDAY, MONDAY + timedelta(days=3)])
def test_each_week_aims_within_the_bounds_of_the_weeks_supposed_before_it(today):
    v = view(today)
    week, _ = suggest.plan(v)
    weeks = ahead.project(v, week, None, ahead.AHEAD_WEEKS)
    load = {d: x.load for d, x in v.days.items()}
    load |= {s.day: s.load for s in [*week.values(), *all_days(weeks)]}
    assert weeks
    for _, info in weeks:
        start = info["start"]
        before = [sum(load.get(start - timedelta(days=7 * k - i), 0.0) for i in range(7)) for k in range(6, 0, -1)]
        usual_load = statistics.median(before)
        ceiling = max(suggest.WEEK_STEP * max(before[-2:]), 0.4 * usual_load)
        assert info["target"] <= min((1 + suggest.WEEK_RAISE) * usual_load, ceiling) + 1e-6, start
        assert info["target"] >= min(suggest.LIGHT_SHARE * usual_load, ceiling) - 1e-6, start


def test_the_day_after_a_session_run_as_proposed_stays_easy():
    seen = 0
    for (_, (before, _)), (m, (p, _)) in itertools.pairwise(mornings(view(MONDAY))):
        if before[m.day - timedelta(days=1)].kind == "quality":
            assert p[m.day].kind == "easy", m.day
            assert "after_recover" in codes(p[m.day]), m.day
            seen += 1
    assert seen >= 2 * ahead.AHEAD_WEEKS


@pytest.mark.parametrize(
    ("strong", "expected"),
    [
        (True, ("vo2max", {"code": "profile_upkeep", "block": "hills"})),
        (False, ("threshold", {"code": "block_upkeep", "block": "hills"})),
    ],
)
def test_a_long_end_profile_reaches_the_upkeep_of_a_hills_week_projected(strong, expected):
    days, info = projected(view(MONDAY, long_end_strong=strong))[0]
    assert info["block"] == "hills"
    upkeep = [(s.session["type"], r) for s in days.values() for r in s.reasons if r["code"].endswith("_upkeep")]
    assert upkeep == [expected]


def test_a_pause_this_morning_projects_nothing():
    v = view(MONDAY, paused=frozenset({MONDAY}))
    assert projected(v) == []


RACE_DAY = SUNDAY + timedelta(weeks=3)  # the Sunday of the third week ahead


def phase_of(v: View, start: date) -> str | None:
    c = suggest.countdown(replace(v, day=start), start)
    return None if c is None else c.phase


MARATHON_TABLE = suggest.SPECIFIC_SESSIONS["marathon"]


def goal_main(days: dict[date, Suggestion]) -> suggest.Reps | None:
    """The main specific session of a goal a week proposes, as a rank of its table."""
    mains = [s.session for s in days.values() if {"code": "goal_main", "phase": "specific"} in s.reasons]
    if not mains:
        return None
    [m] = mains
    return suggest.Reps(m["type"], m["reps"], m["rep_seconds"], m["recovery_seconds"])


def test_a_main_session_still_ahead_this_week_moves_the_table_on_in_the_weeks_ahead():
    today = MARATHON_SPECIFIC + timedelta(weeks=2)
    runs, recorded = mains_run([0, 1])
    v = morning(today, goal("marathon"), {**steady(today), **runs}, recorded_goal_mains=recorded)
    week, _ = suggest.plan(v)
    assert goal_main(week) == MARATHON_TABLE[2]
    weeks = ahead.project(v, week, None, ahead.AHEAD_WEEKS)
    first, second = (goal_main(days) for days, _ in weeks[:2])
    assert first == MARATHON_TABLE[3]
    # The second week ahead is a light one: it drops a repetition, never the length of one.
    assert second is not None and (second.type, second.seconds) == (MARATHON_TABLE[4].type, MARATHON_TABLE[4].seconds)


def test_a_main_session_missed_this_week_does_not_move_the_table_on_in_the_weeks_ahead():
    today = MARATHON_SPECIFIC + timedelta(weeks=2, days=6)
    missed = MARATHON_SPECIFIC + timedelta(weeks=2, days=2)
    runs, recorded = mains_run([0, 1])
    days = {d: x for d, x in {**steady(today), **runs}.items() if d != missed}
    v = morning(today, goal("marathon"), days, recorded_goal_mains={**recorded, missed: ("pace_marathon", PROPOSED_S)})
    week, _ = suggest.plan(v)
    assert goal_main(week) is None
    assert goal_main(ahead.project(v, week, None, ahead.AHEAD_WEEKS)[0][0]) == MARATHON_TABLE[2]


def test_a_race_three_weeks_ahead_is_run_tapered_for_and_recovered_from():
    race = goal("10k", RACE_DAY)
    v = morning(MONDAY, race)
    weeks = projected(v)
    days3, info3 = weeks[2]
    assert days3[RACE_DAY].kind == "race"
    assert info3["target_why"]["code"] == "taper"
    run = ahead.as_done(days3[RACE_DAY])
    c = suggest.countdown(replace(v, day=info3["start"]), info3["start"])
    assert c is not None
    assert run.load == pytest.approx(suggest.race_load(c))
    assert run.longest_km == run.run_km == race.distance_m / 1000
    days4, info4 = weeks[3]
    assert info4["mode"] != "restart"
    after = [RACE_DAY + timedelta(days=k) for k in range(1, 4)]
    assert [codes(days4[d])[0] for d in after] == ["after_race"] * 3


@pytest.mark.parametrize("kind", ["10k", "half", "marathon"])
def test_the_guards_of_a_week_hold_in_every_week_projected(kind):
    race = goal(kind, RACE_DAY)
    v = morning(MONDAY, race)
    weeks = projected(v)
    days = all_days(weeks)
    for a, b in itertools.pairwise(days):
        for s, n in ((a, b), (b, a)):
            if s.kind == "quality":
                assert n.kind not in ("quality", "long", "race"), (s.day, n.day)
    c = suggest.countdown(replace(v, day=suggest.monday(RACE_DAY)), suggest.monday(RACE_DAY))
    assert c is not None
    no_quality = {RACE_DAY, *c.recovery_days, *(RACE_DAY - timedelta(days=k) for k in (1, 2))}
    assert [s.day for s in days if s.day in no_quality and s.kind == "quality"] == []
    for week, info in weeks:
        phase = phase_of(v, info["start"])
        held = sum(1 for s in week.values() if s.kind == "quality")
        if phase == "taper":
            assert held == suggest.QUALITY_PER_WEEK, info["start"]
        if phase == "race":
            assert held == 1, info["start"]


def after_race() -> View:
    race = goal("10k", MONDAY + timedelta(days=2))
    days = routine(MONDAY + timedelta(days=3))
    days[race.day] = Day(race.day, 120.0, 110.0, 1500.0, 40.0, 120.0, 10.0, 10.0, 40.0)
    return morning(race.day + timedelta(days=1), race, days)


def returning() -> View:
    return view(MONDAY, {d: x for d, x in routine(MONDAY).items() if (MONDAY - d).days > 8})


MORNINGS = {
    "monday": lambda: view(MONDAY),
    "sunday": lambda: view(SUNDAY),
    "race_day": lambda: morning(MONDAY + timedelta(days=2), goal("10k", MONDAY + timedelta(days=2))),
    "after_race": after_race,
    "return": returning,
    "no_history": lambda: view(MONDAY, {}),
}


@pytest.mark.parametrize("name", sorted(MORNINGS))
def test_four_whole_weeks_follow_this_one_from_any_morning(name):
    v = MORNINGS[name]()
    weeks = projected(v)
    first = suggest.monday(v.day) + timedelta(weeks=1)
    assert [info["start"] for _, info in weeks] == [first + timedelta(weeks=k) for k in range(ahead.AHEAD_WEEKS)]
    for days, info in weeks:
        assert list(days) == [info["start"] + timedelta(days=i) for i in range(7)]
        assert {s.kind for s in days.values()} <= {"easy", "quality", "long", "race", "rest"}
        assert info["mode"] != "restart"


def test_a_session_run_as_proposed_is_a_session_with_the_figures_it_was_given():
    s = Suggestion(MONDAY, "quality", 52.0, 104.0, session={"type": "threshold", "reps": 3}, km=10.5)
    d = ahead.as_done(s)
    assert d.hard
    assert (d.day, d.load, d.slot_load, d.run_minutes, d.all_minutes) == (MONDAY, 104.0, 104.0, 52.0, 52.0)
    assert d.run_km == d.longest_km == 10.5


def test_a_long_run_with_blocks_is_run_but_not_counted_as_a_session():
    blocks = {"type": "steady", "reps": 2, "rep_seconds": 600, "recovery_seconds": 180}
    s = Suggestion(SUNDAY, "long", 95.0, 130.0, session=blocks, distance_km=17.0, km=17.0)
    d = ahead.as_done(s)
    assert d.ran and not d.hard
    assert (d.load, d.run_minutes, d.all_minutes, d.run_km, d.longest_km) == (130.0, 95.0, 95.0, 17.0, 17.0)


@pytest.mark.parametrize(
    "s",
    [
        Suggestion(SUNDAY - timedelta(days=1), "easy", 30.0, 0.0, optional=True, km=5.5),
        Suggestion(MONDAY, "rest"),
        Suggestion(MONDAY, "pause"),
    ],
)
def test_a_day_rest_would_do_for_leaves_nothing_behind(s):
    d = ahead.as_done(s)
    assert not d.ran
    assert (d.load, d.run_minutes, d.all_minutes, d.run_km, d.longest_km) == (0.0, 0.0, 0.0, 0.0, 0.0)


def test_a_run_recorded_today_stands_for_todays_suggestion():
    v = view(SUNDAY)
    week, _ = suggest.plan(v)
    long_run = Day(SUNDAY, 200.0, 0.0, 0.0, 130.0, 200.0, 25.0, 25.0, 130.0)
    by_hand = ahead.project(replace(v, days={**v.days, SUNDAY: long_run}), {}, None, ahead.AHEAD_WEEKS)
    assert_same(ahead.project(v, week, long_run, ahead.AHEAD_WEEKS), by_hand)
    assert by_hand[0][1]["long_km"] != pytest.approx(projected(v)[0][1]["long_km"]), "the run must show"


def test_a_ride_recorded_today_leaves_todays_run_as_proposed():
    # A Sunday whose long run is longer than the base: without it, next week's long run shows the difference.
    sunday = SUNDAY + timedelta(weeks=2)
    assert suggest.block(suggest.monday(sunday))[1] == 2
    v = view(sunday)
    week, _ = suggest.plan(v)
    ride = Day(sunday, 150.0, 60.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert not ride.ran
    assert_same(ahead.project(v, week, ride, ahead.AHEAD_WEEKS), projected(v))
    taken = ahead.project(replace(v, days={**v.days, sunday: ride}), {}, None, ahead.AHEAD_WEEKS)
    assert taken[0][1]["long_km"] != pytest.approx(projected(v)[0][1]["long_km"]), "the ride must show if taken"


OUTLINE_DAY = {"day", "kind", "optional"}
OUTLINE_WEEK = {"start", "block", "block_week", "target", "days"}
NEXT_WEEK_ONLY = {"target_why", "mode", "projected", "projected_km", "long_km", "minutes", "km", "load"}


def page(ran_minutes: float | None = None, paused: frozenset[date] = frozenset(), **more: Any) -> dict:
    """The suggestion `build` gives on MONDAY after four months of runs, with a run recorded that day if asked."""
    runs = [(i, MONDAY - timedelta(days=i), "running", 45.0) for i in range(1, 120, 2)]
    if ran_minutes is not None:
        runs.append((0, MONDAY, "running", ran_minutes))
    activities, parts = outings(*runs)
    comp = SimpleNamespace(markers=lambda d: QUIET, resting={}, hrv_values={})
    return suggest.build(comp, activities, parts, 240.0, 250.0, 0.06, MONDAY, paused, **more)[0]


def test_only_the_week_after_this_one_carries_figures_and_the_later_ones_their_target_alone():
    out = page()
    assert "ahead" in out
    shown = out["ahead"]
    assert shown["next"] is not None
    week = shown["next"]["week"]
    assert all(isinstance(week[k], float) for k in ("target", "projected", "projected_km", "long_km")), week
    assert week["mode"] in ("normal", "light") and week["target_why"]["code"]
    assert len(shown["next"]["days"]) == 7
    assert any(d["minutes"] > 0 and d["km"] for d in shown["next"]["days"])
    assert len(shown["outline"]) == ahead.AHEAD_WEEKS - 1
    for w in shown["outline"]:
        assert set(w) == OUTLINE_WEEK
        assert not set(w) & NEXT_WEEK_ONLY
        assert isinstance(w["target"], float), w
        assert len(w["days"]) == 7
        assert all(set(d) == OUTLINE_DAY for d in w["days"]), w["days"]
    sent = ts_schema.Suggestion.model_validate(out).model_dump(mode="json")["ahead"]
    assert sent["next"]["week"]["target"] == pytest.approx(week["target"])
    for w, given in zip(sent["outline"], shown["outline"], strict=True):
        assert set(w) == OUTLINE_WEEK
        assert w["target"] == pytest.approx(given["target"])
        assert all(set(d) == OUTLINE_DAY for d in w["days"]), w["days"]
    assert set(ts_schema.SuggestionOutlineWeek.model_fields) == OUTLINE_WEEK
    assert set(ts_schema.SuggestionOutlineDay.model_fields) == OUTLINE_DAY


def test_the_page_gives_the_first_week_projected_in_full_and_the_others_by_their_shape():
    v = view(MONDAY)
    weeks = projected(v)
    shown = suggest.weeks_ahead(weeks)
    first, figures = weeks[0]
    assert shown["next"]["week"]["start"] == (MONDAY + timedelta(weeks=1)).isoformat()
    assert shown["next"]["week"]["target"] == figures["target"]
    assert shown["next"]["week"]["long_km"] == figures["long_km"]
    assert shown["next"]["days"] == [suggest.describe(s) for s in first.values()]
    # Ranks that share a target could not tell each week's own target from the first one's.
    assert len({info["target"] for _, info in weeks[1:]}) > 1, [info["target"] for _, info in weeks]
    assert [w["start"] for w in shown["outline"]] == [(MONDAY + timedelta(weeks=k)).isoformat() for k in (2, 3, 4)]
    for w, (days, info) in zip(shown["outline"], weeks[1:], strict=True):
        assert (w["block"], w["block_week"]) == (info["block"], info["block_week"])
        assert w["target"] == info["target"]
        assert w["days"] == [{"day": d.isoformat(), "kind": s.kind, "optional": s.optional} for d, s in days.items()]
    out = page()["ahead"]
    assert out["next"]["week"]["start"] == (MONDAY + timedelta(weeks=1)).isoformat()
    assert [w["start"] for w in out["outline"]] == [(MONDAY + timedelta(weeks=k)).isoformat() for k in (2, 3, 4)]


def test_a_run_recorded_today_unlike_the_one_proposed_changes_the_weeks_ahead():
    long_run = page(ran_minutes=150.0)
    assert long_run["days"][0]["is_done"]
    assert long_run["ahead"] != page()["ahead"]


def test_a_pause_today_shows_no_week_ahead():
    assert page(paused=frozenset({MONDAY}))["ahead"] == {"next": None, "outline": []}


def test_a_session_moved_to_sunday_leaves_the_next_monday_easy():
    moved = page(moves={"main": SUNDAY})
    assert page()["days"][-1]["kind"] != "quality"
    assert moved["days"][-1]["kind"] == "quality"
    monday = moved["ahead"]["next"]["days"][0]
    assert monday["kind"] == "easy"
    assert "after_recover" in [r["code"] for r in monday["reasons"]]
    assert moved["ahead"] != page()["ahead"]


def test_a_suggestion_kept_from_before_the_weeks_ahead_still_reads():
    out = page()
    del out["ahead"]
    assert ts_schema.Suggestion.model_validate(out).ahead == ts_schema.SuggestionAhead(next=None, outline=[])
