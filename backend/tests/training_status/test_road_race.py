"""A road race at another distance: its time, its preparation, its race-pace sessions and its race day."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from modules.training_status import predict, schema, suggest
from modules.training_status.suggest import Day, View

from .histories import GAMMA
from .histories import LEVEL as HOUR_LEVEL
from .test_goal import LEVEL, RACE, RACE_WEEK, RACES, codes, day_of, morning, ran_for, steady

# Times of the race itself, chosen so that the pace of its profile's race falls outside its band: the half above
# runs 251 to 258 s/km, the 10 km 232 to 238.
ROAD = {
    12000.0: {"seconds": 2800.0, "low": 2740.0, "high": 2880.0},
    15000.0: {"seconds": 3450.0, "low": 3380.0, "high": 3540.0},
    32000.0: {"seconds": 7700.0, "low": 7500.0, "high": 7950.0},
}
STANDARD = ("pace_5k", "pace_10k", "pace_half", "pace_marathon")


def road(km: float, day: date = RACE, target: int | None = None) -> suggest.Goal:
    return suggest.Goal(day, km * 1000, "road", target_seconds=target)


def races_of(race: suggest.Goal) -> dict[str, dict[str, float]]:
    return {**RACES, "road": ROAD[race.distance_m]}


def free_morning(today: date, race: suggest.Goal, days: dict[date, Day] | None = None, **more) -> View:
    return replace(morning(today, race, days, **more), races=races_of(race))


def countdown(today: date, race: suggest.Goal, recorded: dict | None = None) -> suggest.Countdown:
    races = races_of(race) if race.kind == "road" else RACES
    view = View(today, {}, [], goal=race, races=races, level=LEVEL, recorded_goal_mains=recorded or {})
    c = suggest.countdown(view, suggest.monday(today))
    assert c is not None
    return c


def standard(kind: str) -> suggest.Goal:
    return suggest.Goal(RACE, predict.RACE_DISTANCES[kind], kind)


# The profile


@pytest.mark.parametrize(
    ("km", "profile"),
    [
        (3.0, "5k"),
        (7.0, "5k"),
        (7.1, "10k"),
        (14.5, "10k"),
        (14.6, "half"),
        (29.8, "half"),
        (29.9, "marathon"),
        (43.0, "marathon"),
    ],
)
def test_a_road_race_follows_the_standard_distance_nearest_in_log_distance(km, profile):
    assert predict.race_profile(km * 1000) == profile


def test_each_standard_distance_is_its_own_profile():
    assert {name: predict.race_profile(metres) for name, metres in predict.RACE_DISTANCES.items()} == {
        name: name for name in predict.RACE_DISTANCES
    }


# Its time


def day_level() -> predict.DayLevel:
    return predict.DayLevel(0, HOUR_LEVEL, 0.05, sd_slow=0.06)


def history() -> predict.LevelHistory:
    return predict.LevelHistory(GAMMA, True, gamma_sd=0.01)


def first_marathon(weekly_km: float, long_run: float) -> predict.MarathonEstimate:
    estimate = predict.marathon(day_level(), history(), weekly_km, long_run, 0)
    assert estimate.experience > 0, "never run a marathon"
    return estimate


def test_at_a_standard_distance_the_time_by_metres_is_the_time_by_name():
    half = predict.half_preparation(30.0, 0.5)
    estimate = first_marathon(35.0, 0.5)
    assert half[0] > 0 and estimate.cost > 0
    for name in ("5k", "10k", "half"):
        by_name = predict.race_prediction(day_level(), name, history(), *(half if name == "half" else (0.0, 0.0)))
        by_metres = predict.road_race(day_level(), predict.RACE_DISTANCES[name], history(), half, estimate)
        assert by_metres == pytest.approx(by_name, rel=1e-12), name


def test_the_time_grows_with_the_distance_and_the_pace_slows_without_a_step():
    ready = predict.marathon(day_level(), history(), 100.0, 1.0, 2)
    assert ready.cost == 0.0
    kms = [3.0, 5.0, 7.0, 8.0, 10.0, 12.0, 15.0, 20.0, 21.0975, 25.0, 30.0, 40.0, 42.195]
    times = [predict.road_race(day_level(), km * 1000, history(), (0.0, 0.0), ready)[0] for km in kms]
    paces = [t / km for t, km in zip(times, kms, strict=True)]
    assert times == sorted(times) and len(set(times)) == len(times)
    assert paces == sorted(paces) and len(set(paces)) == len(paces)
    by_name = {name: predict.race_prediction(day_level(), name, history())[0] for name in ("10k", "half")}
    fifteen = predict.road_race(day_level(), 15000.0, history(), (0.0, 0.0), ready)[0] / 15
    assert by_name["10k"] / 10 < fifteen < by_name["half"] / 21.0975


def test_no_cost_up_to_10_km_and_a_30_km_costs_between_the_half_and_the_marathon():
    half = predict.half_preparation(30.0, 0.5)
    estimate = first_marathon(35.0, 0.5)
    assert half[0] < estimate.cost
    for metres in (3000.0, 5000.0, 8000.0, 10000.0):
        assert predict.road_race_lack(metres, half, estimate) == (0.0, 0.0), metres
    cost, unsure = predict.road_race_lack(30000.0, half, estimate)
    assert half[0] < cost < estimate.cost
    assert min(half[1], estimate.unsure) < unsure < max(half[1], estimate.unsure)
    assert predict.road_race_lack(21097.5, half, estimate) == pytest.approx(half)


def test_a_first_marathon_s_price_is_not_that_of_a_30_km():
    half = predict.half_preparation(30.0, 0.5)
    estimate = first_marathon(35.0, 0.5)
    seasoned = replace(estimate, experience=0.0)
    assert predict.road_race_lack(42195.0, half, estimate) == pytest.approx((estimate.cost, estimate.unsure))
    assert predict.road_race_lack(42195.0, half, estimate) != pytest.approx(estimate.lack)
    for metres in (25000.0, 30000.0, 40000.0):
        assert predict.road_race_lack(metres, half, estimate) == predict.road_race_lack(metres, half, seasoned)
        assert predict.road_race(day_level(), metres, history(), half, estimate) == predict.road_race(
            day_level(), metres, history(), half, seasoned
        )


def test_below_5_km_the_range_keeps_the_floor_of_the_5_km():
    assert predict.log_interpolated(3000.0, predict.RANGE_FLOOR) == predict.RANGE_FLOOR["5k"]
    low, high = predict.log_interpolated(15000.0, predict.RANGE_FLOOR)
    assert predict.RANGE_FLOOR["10k"][0] < low < predict.RANGE_FLOOR["half"][0]
    assert predict.RANGE_FLOOR["10k"][1] < high < predict.RANGE_FLOOR["half"][1]


# Its preparation


@pytest.mark.parametrize(("km", "profile"), [(12.0, "10k"), (15.0, "half"), (32.0, "marathon")])
def test_a_road_race_has_the_weeks_taper_and_easy_days_of_its_profile(km, profile):
    free, same = countdown(RACE_WEEK, road(km)), countdown(RACE_WEEK, standard(profile))
    assert free.road == profile
    assert (free.specific_weeks, free.first_taper_day, free.first_specific, free.recovery_days) == (
        same.specific_weeks,
        same.first_taper_day,
        same.first_specific,
        same.recovery_days,
    )
    lead = free.first_specific - timedelta(weeks=1)
    assert countdown(lead, road(km)).phase == ("lead" if profile == "marathon" else "general")


def test_after_a_15_km_three_easy_days_then_the_cycle():
    assert [countdown(RACE + timedelta(days=k), road(15)).phase for k in range(1, 5)] == [
        "recovery",
        "recovery",
        "recovery",
        "after",
    ]


@pytest.mark.parametrize(("km", "profile"), [(12.0, "10k"), (15.0, "half"), (32.0, "marathon")])
def test_the_race_pace_sessions_are_the_profile_s_table_under_race_pace(km, profile):
    race = road(km)
    first = countdown(RACE_WEEK, race)
    table = suggest.SPECIFIC_SESSIONS[profile]
    days = steady(first.first_specific)
    recorded: dict[date, tuple[str, float]] = {}
    types: set[str] = set()
    start = first.first_specific
    while start <= RACE_WEEK:
        view = free_morning(start, race, days, recorded_goal_mains=recorded)
        c = suggest.countdown(view, start)
        assert c is not None
        rank = min(c.index, len(table) - 1) if c.phase == "specific" else -1
        main = suggest.goal_sessions(c)[0]
        assert main is not None
        assert (main.type, main.reps, main.seconds, main.recovery) == ("pace_race", *table[rank][1:]), (start, c.step)
        plan, _ = suggest.plan(view)
        types |= {s.session["type"] for s in plan.values() if s.session is not None}
        [(d, s)] = [(d, s) for d, s in plan.items() if s.kind == "quality" and s.session["main"]]
        assert s.session["type"] == "pace_race"
        for k in range(7):
            x = start + timedelta(days=k)
            days[x] = ran_for(x, s.session["seconds"] / 60) if x == d else day_of(x) or Day(x)
        if {"code": "goal_main", "phase": "specific"} in s.reasons:
            recorded[d] = (s.session["type"], s.session["seconds"])
        start += timedelta(weeks=1)
    assert "pace_race" in types and not types & set(STANDARD)


def test_a_half_keeps_its_half_pace_sessions_and_a_trail_its_profile_s():
    assert suggest.goal_sessions(countdown(RACE_WEEK - timedelta(weeks=4), standard("half")))[0].type == "pace_half"
    trail = suggest.Goal(RACE, 25000.0, "trail", 200.0)
    c = countdown(RACE_WEEK - timedelta(weeks=4), trail)
    assert suggest.goal_sessions(c)[0].type == f"pace_{c.road}"


def test_a_race_pace_session_run_moves_the_table_a_half_pace_one_does_not_and_a_new_distance_keeps_the_rank():
    twelve, fifteen = countdown(RACE_WEEK, road(12)), countdown(RACE_WEEK, road(15))
    assert fifteen.first_specific < twelve.first_specific
    wednesday = twelve.first_specific + timedelta(weeks=1, days=2)
    today = twelve.first_specific + timedelta(weeks=3)
    seconds = 3000.0
    days = {wednesday: ran_for(wednesday, suggest.MAIN_DONE_SHARE * seconds / 60)}

    def step(race: suggest.Goal, kind: str) -> int:
        view = free_morning(today, race, days, recorded_goal_mains={wednesday: (kind, seconds)})
        c = suggest.countdown(view, suggest.monday(today))
        assert c is not None and c.phase == "specific"
        return c.step

    assert step(road(12), "pace_race") == 1
    assert step(road(12), "pace_10k") == 0
    assert step(road(15), "pace_race") == 1
    assert step(road(15), "pace_half") == 0


@pytest.mark.parametrize(("km", "preferred"), [(12.0, 1), (15.0, 3)])
def test_the_race_pace_session_keeps_the_preferred_day_of_its_profile_s_session(km, preferred):
    today = RACE_WEEK - timedelta(weeks=4)
    plan, _ = suggest.plan(free_morning(today, road(km), preferred={"vo2max": 1, "threshold": 3}))
    [main] = [d for d, s in plan.items() if s.kind == "quality" and s.session["main"]]
    assert plan[main].session["type"] == "pace_race"
    assert main == today + timedelta(days=preferred)


# Its pace


def pace_day(plan: dict) -> suggest.Suggestion:
    [day] = [s for s in plan.values() if s.kind == "quality" and s.session["type"] == "pace_race"]
    return day


def band(race: suggest.Goal) -> tuple[float, float]:
    s = pace_day(suggest.plan(free_morning(RACE_WEEK - timedelta(weeks=4), race))[0]).session
    return s["pace_slow"], s["pace_fast"]


def test_the_band_of_a_road_race_is_its_own_time_over_its_own_distance():
    fifteen, twelve = ROAD[15000.0], ROAD[12000.0]
    assert band(road(15)) == pytest.approx((fifteen["high"] / 15, fifteen["seconds"] / 15))
    assert band(road(12)) == pytest.approx((twelve["seconds"] / 12, twelve["low"] / 12))
    half_pace = RACES["half"]["seconds"] / 21.0975
    assert not band(road(15))[1] <= half_pace <= band(road(15))[0]


def test_a_time_aimed_at_slower_than_today_s_sets_the_race_pace_edge():
    assert band(road(15, target=3600))[1] == pytest.approx(240.0)


def test_a_time_aimed_at_more_than_3_percent_faster_is_held_and_says_so_over_the_race_s_distance():
    fifteen = ROAD[15000.0]
    plan, _ = suggest.plan(free_morning(RACE_WEEK - timedelta(weeks=4), road(15, target=3200)))
    paced = pace_day(plan)
    assert (paced.session["pace_slow"], paced.session["pace_fast"]) == pytest.approx(
        (fifteen["high"] / 15 * 0.97, fifteen["seconds"] / 15 * 0.97)
    )
    assert {
        "code": "goal_pace_capped",
        "goal_pace_s_km": pytest.approx(3200 / 15),
        "kept_pace_s_km": pytest.approx(fifteen["seconds"] * 0.97 / 15),
        "bound_share": suggest.GOAL_PACE_CAP,
    } in paced.reasons


def test_a_session_kept_with_its_race_pace_reads_back():
    plan, _ = suggest.plan(free_morning(RACE_WEEK - timedelta(weeks=4), road(15)))
    kept = suggest.describe(pace_day(plan))
    assert schema.SuggestedDay.model_validate(kept).model_dump(mode="json")["session"]["type"] == "pace_race"


# What the page shows


def test_a_15_km_shows_its_own_time_pace_and_splits():
    today = RACE_WEEK - timedelta(weeks=4)
    shown = suggest.goal_of(free_morning(today, road(15)), "normal")
    assert shown is not None
    fifteen = ROAD[15000.0]
    assert (shown["kind"], shown["distance_m"]) == ("road", 15000.0)
    assert (shown["expected_seconds"], shown["low_seconds"], shown["high_seconds"]) == tuple(fifteen.values())
    assert shown["pace"] == round(fifteen["seconds"] / 15) == 230
    assert shown["passages"] == [{"km": 5.0, "seconds": 1150}, {"km": 10.0, "seconds": 2300}]
    aimed = suggest.goal_of(free_morning(today, road(15, target=3600)), "normal")
    assert aimed is not None
    assert (aimed["pace"], aimed["passages"]) == (240, [{"km": 5.0, "seconds": 1200}, {"km": 10.0, "seconds": 2400}])
    assert schema.SuggestionGoal.model_validate(shown).distance_m == 15000.0


def test_every_goal_says_its_distance():
    today = RACE_WEEK - timedelta(weeks=4)
    trail = suggest.Goal(RACE, 25000.0, "trail", 200.0)
    for race in (standard("half"), trail):
        shown = suggest.goal_of(morning(today, race), "normal")
        assert shown is not None and shown["distance_m"] == race.distance_m


@pytest.mark.parametrize(
    ("km", "marks"),
    [
        (7.0, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]),
        (12.0, [2.0, 4.0, 6.0, 8.0, 10.0]),
        (15.0, [5.0, 10.0]),
        (15.2, [5.0, 10.0]),
        (20.0, [5.0, 10.0, 15.0]),
        (25.0, [5.0, 10.0, 15.0, 20.0]),
        (30.0, [5.0, 10.0, 15.0, 20.0, 25.0]),
    ],
)
def test_the_splits_of_a_road_race_fall_every_step_of_its_profile_short_of_the_finish(km, marks):
    pace, passages = suggest.race_splits("road", km * 240, None, km * 1000)
    assert pace == 240
    assert [p["km"] for p in passages] == marks
    assert all(p["seconds"] == round(240 * p["km"]) for p in passages)


def test_a_goal_kept_before_its_distance_existed_reads_back_without_it():
    kept = {
        "kind": "half",
        "day": "2027-03-07",
        "days_left": 20,
        "phase": "specific",
        "expected_seconds": 5300.0,
        "low_seconds": 5170.0,
        "high_seconds": 5450.0,
        "target_seconds": None,
        "specific_weeks": 8,
        "specific_weeks_left": 3,
    }
    assert schema.SuggestionGoal.model_validate(kept).distance_m is None


# Its race day


def test_the_race_day_of_a_15_km_is_15_km_in_its_time_done_at_12_km_run():
    race = road(15)
    plan, _ = suggest.plan(free_morning(RACE_WEEK, race))
    day = plan[RACE]
    assert (day.kind, day.distance_km) == ("race", 15.0)
    assert day.minutes == pytest.approx(ROAD[15000.0]["seconds"] / 60)
    assert codes(day) == ["race"] and day.reasons == [{"code": "race", "kind": "road"}]
    eleven = Day(RACE, 100.0, 50.0, 0.0, 45.0, 100.0, 11.0, 11.0, 45.0)
    twelve = Day(RACE, 100.0, 50.0, 0.0, 48.0, 100.0, 12.0, 12.0, 48.0)
    assert not suggest.describe(day, eleven, race)["is_done"]
    assert suggest.describe(day, twelve, race)["is_done"]
