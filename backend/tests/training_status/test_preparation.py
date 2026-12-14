"""A race preparation in facts: the weeks whose main specific session was run, and how far back they are read."""

from datetime import date, timedelta

import pytest

from modules.training_status import suggest

from .test_goal import MARATHON_SPECIFIC, PROPOSED_S, RACE, RACE_WEEK, followed, goal, morning, ran_for


def weeks_run(today: date, days: dict, recorded: dict) -> set[date]:
    view = morning(today, goal("marathon"), days, recorded_goal_mains=recorded)
    c = suggest.countdown(view, suggest.monday(today))
    assert c is not None
    return suggest.main_weeks_run(view, c, today)


def test_a_main_session_proposed_counts_from_four_fifths_of_its_time_and_one_not_proposed_never():
    full, short, free = (MARATHON_SPECIFIC + timedelta(weeks=w, days=2) for w in range(3))
    days = {
        full: ran_for(full, suggest.MAIN_DONE_SHARE * PROPOSED_S / 60),
        short: ran_for(short, 0.79 * PROPOSED_S / 60),
        free: ran_for(free, PROPOSED_S / 60),
    }
    recorded = dict.fromkeys((full, short), ("pace_marathon", PROPOSED_S))

    assert weeks_run(MARATHON_SPECIFIC + timedelta(weeks=4), days, recorded) == {MARATHON_SPECIFIC}


def test_a_marathon_pace_session_run_in_full_counts_though_the_day_is_not_read_as_hard():
    wednesday = MARATHON_SPECIFIC + timedelta(days=2)
    days = {wednesday: ran_for(wednesday, PROPOSED_S / 60)}
    recorded = {wednesday: ("pace_marathon", PROPOSED_S)}
    assert not days[wednesday].hard

    assert weeks_run(MARATHON_SPECIFIC + timedelta(weeks=1), days, recorded) == {MARATHON_SPECIFIC}


def test_the_rule_reads_the_whole_specific_phase_whatever_its_bound():
    recorded = followed()
    days = {d: ran_for(d, PROPOSED_S / 60) for d in recorded}

    assert weeks_run(RACE + timedelta(days=10), days, recorded) == {suggest.monday(d) for d in recorded}


def test_a_main_session_run_on_the_first_specific_day_counts():
    days = {MARATHON_SPECIFIC: ran_for(MARATHON_SPECIFIC, PROPOSED_S / 60)}
    recorded = {MARATHON_SPECIFIC: ("pace_marathon", PROPOSED_S)}

    assert weeks_run(MARATHON_SPECIFIC + timedelta(weeks=1), days, recorded) == {MARATHON_SPECIFIC}


def test_the_suggestions_are_read_from_today_before_the_race_and_from_the_race_after_it():
    back = timedelta(days=suggest.RECORDED_GOAL_DAYS)
    before = RACE - timedelta(days=30)

    assert suggest.first_recorded_goal_day(RACE, before) == before - back
    assert suggest.first_recorded_goal_day(RACE, RACE) == RACE - back
    assert suggest.first_recorded_goal_day(RACE, RACE + timedelta(days=40)) == RACE - back


# A marathon on Sunday 7 March 2027: lead from 23 November, specific from 21 December, taper from 15 February.
LEAD = MARATHON_SPECIFIC - timedelta(weeks=suggest.MARATHON_LONG_LEAD_WEEKS)
PAUSED_WEEK = date(2026, 12, 7)
LONGEST_DAY = date(2026, 12, 27)
TODAY = date(2027, 1, 13)  # a Wednesday of the fourth specific week
RACE_KM = 42.2


def km(d: date, distance: float) -> suggest.Day:
    return ran_for(d, distance * 6)


def preparation_days(until: date) -> dict:
    """10 km on Tuesday and Thursday, 12 km on Sunday, 32 km a week, from the week before the lead.

    The Sunday before the lead holds 30 km, which is no part of the preparation. The paused week holds 6 km, the
    25 km on `LONGEST_DAY` makes its week 45 km, and the race is run on its day.
    """
    out = {}
    d = LEAD - timedelta(weeks=1)
    while d < until:
        if d == RACE:
            out[d] = km(d, RACE_KM)
        elif d == LONGEST_DAY:
            out[d] = km(d, 25.0)
        elif d == LEAD - timedelta(days=1):
            out[d] = km(d, 30.0)
        elif suggest.monday(d) == PAUSED_WEEK:
            if d.weekday() == 6:
                out[d] = km(d, 6.0)
        elif d.weekday() in (1, 3):
            out[d] = km(d, 10.0)
        elif d.weekday() == 6:
            out[d] = km(d, 12.0)
        d += timedelta(days=1)
    return out


PAUSED = frozenset(PAUSED_WEEK + timedelta(days=k) for k in range(5))
# The main session proposed on two specific Tuesdays and run in full; none recorded on 29 December.
RECORDED = dict.fromkeys((date(2026, 12, 22), date(2027, 1, 5)), ("pace_marathon", PROPOSED_S))


def prepared(today: date, race=None, days: dict | None = None, **more) -> dict | None:
    view = morning(
        today,
        goal("marathon") if race is None else race,
        preparation_days(today) if days is None else days,
        paused=PAUSED,
        recorded_goal_mains=RECORDED,
        **more,
    )
    return suggest.goal_of(view, "normal")


def mondays(first: date, last: date) -> list[str]:
    return [(first + timedelta(weeks=k)).isoformat() for k in range((last - first).days // 7 + 1)]


def by_start(g: dict) -> dict[str, dict]:
    return {w["start_date"]: w for w in g["weeks"]}


def facts(run_km: float, longest: float, main: bool = False) -> dict:
    return {"run_km": run_km, "longest_run_km": longest, "is_main_session_run": main}


def test_a_marathon_read_in_its_specific_phase_shows_the_weeks_since_the_lead_and_what_was_run():
    g = prepared(TODAY, ran_today=km(TODAY, 5.0))
    assert g is not None
    assert [w["start_date"] for w in g["weeks"]] == mondays(LEAD, RACE_WEEK)
    weeks = by_start(g)
    assert [weeks[d]["phase"] for d in mondays(LEAD, PAUSED_WEEK + timedelta(weeks=1))] == ["lead"] * 4
    assert weeks["2026-12-21"]["phase"] == "specific"
    assert weeks["2026-11-30"]["done"] == facts(32.0, 12.0)
    assert weeks["2026-12-07"]["done"] == facts(6.0, 6.0)
    assert weeks["2026-12-21"]["done"] == facts(45.0, 25.0, main=True)
    assert weeks["2026-12-28"]["done"] == facts(32.0, 12.0)
    assert weeks["2027-01-04"]["done"] == facts(32.0, 12.0, main=True)
    # This week, Monday to today: Tuesday's 10 km and the 5 km run this morning.
    assert weeks["2027-01-11"]["done"] == facts(15.0, 10.0)
    assert all(weeks[d]["done"] is None for d in mondays(date(2027, 1, 18), RACE_WEEK))
    # A past fourth week is no longer light; one ahead still is.
    assert weeks["2026-12-21"]["is_light"] is False
    assert weeks["2027-01-18"]["is_light"] is True
    assert g["preparation"] == {
        "start_date": LEAD.isoformat(),
        "longest_run_km": 25.0,
        "longest_run_date": LONGEST_DAY.isoformat(),
        # The six weeks ended out of pause, 5 × 32 + 45 km; this week is not ended.
        "weekly_run_km": 34.2,
        "main_sessions_run": 2,
    }


def test_a_week_carries_the_km_my_week_adds_up_from_its_days():
    thursday = date(2027, 1, 14)
    days = {thursday - timedelta(days=k): km(thursday - timedelta(days=k), 5.04) for k in (1, 2, 3)}
    view = morning(thursday, goal("marathon"), days)
    g = suggest.goal_of(view, "normal")
    assert g is not None
    shown = sum(d["km"] for d in suggest.done_days(view))
    assert by_start(g)["2027-01-11"]["done"]["run_km"] == shown == 15.0


def test_before_the_lead_there_is_no_preparation_and_no_week_behind():
    today = date(2026, 11, 18)
    g = prepared(today)
    assert g is not None
    assert g["preparation"] is None
    assert g["weeks"][0]["start_date"] == "2026-11-16"
    assert all(w["done"] is None for w in g["weeks"])


def test_a_race_set_late_shows_its_specific_weeks_already_behind():
    half = goal("half")
    g = prepared(TODAY, half)
    assert g is not None
    first = date(2026, 12, 28)
    assert [w["start_date"] for w in g["weeks"]][:3] == mondays(first, TODAY - timedelta(days=2))
    weeks = by_start(g)
    assert weeks["2026-12-28"] == {
        "start_date": "2026-12-28",
        "phase": "specific",
        "is_light": False,
        "done": facts(32.0, 12.0),
    }
    assert weeks["2027-01-04"]["phase"] == "specific" and weeks["2027-01-04"]["done"] == facts(32.0, 12.0)
    assert g["preparation"] == {
        "start_date": first.isoformat(),
        "longest_run_km": 12.0,
        "longest_run_date": "2027-01-03",
        "weekly_run_km": 32.0,
        "main_sessions_run": 0,
    }


# 30 km on the Saturday two weeks after the race: no part of the preparation either.
AFTER = {**preparation_days(RACE + timedelta(days=1)), RACE + timedelta(days=13): km(RACE + timedelta(days=13), 30.0)}


@pytest.mark.parametrize("after", [1, 35])
def test_after_the_race_the_preparation_is_kept_without_the_race(after):
    g = prepared(RACE + timedelta(days=after), days=AFTER)
    assert g is not None
    assert [w["start_date"] for w in g["weeks"]] == mondays(LEAD, RACE_WEEK)
    assert all(w["done"] is not None and w["is_light"] is False for w in g["weeks"])
    weeks = by_start(g)
    assert weeks[RACE_WEEK.isoformat()]["phase"] == "race"
    assert weeks[RACE_WEEK.isoformat()]["done"] == facts(20.0, 10.0)
    assert g["preparation"] == {
        "start_date": LEAD.isoformat(),
        "longest_run_km": 25.0,
        "longest_run_date": LONGEST_DAY.isoformat(),
        # The thirteen weeks ended out of pause before the race week, 12 × 32 + 45 km.
        "weekly_run_km": 33.0,
        "main_sessions_run": 2,
    }


def test_a_run_after_a_midweek_race_is_out_of_its_week():
    wednesday = date(2027, 3, 3)
    days = {
        date(2027, 3, 2): km(date(2027, 3, 2), 10.0),
        wednesday: km(wednesday, 21.1),
        date(2027, 3, 4): km(date(2027, 3, 4), 8.0),
    }
    g = prepared(date(2027, 3, 5), goal("half", wednesday), days)
    assert g is not None
    assert by_start(g)["2027-03-01"]["done"] == facts(10.0, 10.0)


def test_eight_weeks_after_the_race_the_goal_is_gone():
    assert prepared(RACE + timedelta(weeks=8), days=AFTER) is None


def test_a_race_week_read_after_a_midweek_race_is_not_light_whatever_the_mode():
    wednesday = date(2027, 3, 17)
    assert suggest.fourth_week(suggest.monday(wednesday))
    g = suggest.goal_of(morning(date(2027, 3, 19), goal("half", wednesday), {}), "light")
    assert g is not None
    assert g["weeks"][-1]["start_date"] == "2027-03-15"
    assert all(w["is_light"] is False for w in g["weeks"])


def test_a_preparation_without_any_run_has_no_longest_run():
    g = prepared(TODAY, days={})
    assert g is not None
    assert g["preparation"] == {
        "start_date": LEAD.isoformat(),
        "longest_run_km": None,
        "longest_run_date": None,
        "weekly_run_km": 0.0,
        "main_sessions_run": 0,
    }


def test_on_its_first_monday_the_preparation_has_begun_with_no_week_ended():
    g = prepared(LEAD)
    assert g is not None
    assert g["weeks"][0]["start_date"] == LEAD.isoformat()
    assert g["preparation"] == {
        "start_date": LEAD.isoformat(),
        "longest_run_km": None,
        "longest_run_date": None,
        "weekly_run_km": None,
        "main_sessions_run": 0,
    }


def test_a_long_trail_starts_its_preparation_on_its_first_specific_monday():
    trail = suggest.Goal(RACE, 42000.0, "trail", 2000.0)
    g = prepared(TODAY, trail)
    assert g is not None
    assert g["weeks"][0]["start_date"] == MARATHON_SPECIFIC.isoformat()
    assert g["preparation"]["start_date"] == MARATHON_SPECIFIC.isoformat()
