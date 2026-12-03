"""Which session of the week a hard day already stood for, when it was not run on the day it was pinned to."""

from datetime import date, timedelta

from modules.training_status import suggest
from modules.training_status.suggest import Day

from .test_goal import RACE_WEEK, goal, morning
from .test_suggest import MONDAY, routine, view

# The week of MONDAY is a hills block: hills is the main session, threshold the upkeep.
TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = MONDAY + timedelta(days=2)
ROLE_CODES = ("block_main", "block_upkeep", "goal_main", "goal_upkeep")


def hard(d: date) -> Day:
    return Day(d, 100.0, 80.0, 0.0, 50.0, 100.0, 10.0, 10.0, 50.0)


def hard_on(until: date, *sessions: date) -> dict[date, Day]:
    """The routine up to the Monday of `until`'s week, then the sessions run on the days given."""
    days = routine(suggest.monday(until))
    days.update({d: hard(d) for d in sessions})
    return days


def roles_left(plan: dict) -> list[str]:
    return sorted(r["code"] for s in plan.values() for r in s.reasons if r["code"] in ROLE_CODES)


def test_a_session_run_off_its_preferred_day_without_a_record_counts_as_the_main_one():
    plan, _ = suggest.plan(view(WEDNESDAY, hard_on(WEDNESDAY, TUESDAY), preferred={"hills": 5}))
    assert roles_left(plan) == ["block_upkeep"]


def test_a_session_run_off_its_preferred_day_counts_as_the_role_it_was_offered_as():
    v = view(WEDNESDAY, hard_on(WEDNESDAY, TUESDAY), preferred={"hills": 5}, recorded_roles={TUESDAY: "upkeep"})
    plan, _ = suggest.plan(v)
    assert roles_left(plan) == ["block_main"]


def test_a_long_run_offered_and_run_hard_stands_for_no_session():
    v = view(WEDNESDAY, hard_on(WEDNESDAY, TUESDAY), preferred={"hills": 5}, recorded_roles={TUESDAY: "long"})
    plan, _ = suggest.plan(v)
    assert roles_left(plan) == ["block_main"]


def test_a_session_run_on_its_preferred_day_stands_for_its_own_role_whatever_was_recorded():
    v = view(WEDNESDAY, hard_on(WEDNESDAY, TUESDAY), preferred={"hills": 1}, recorded_roles={TUESDAY: "upkeep"})
    plan, _ = suggest.plan(v)
    assert roles_left(plan) == ["block_upkeep"]


def test_a_session_run_on_the_upkeep_preferred_day_stands_for_the_upkeep_alone():
    plan, _ = suggest.plan(view(WEDNESDAY, hard_on(WEDNESDAY, TUESDAY), preferred={"threshold": 1}))
    assert roles_left(plan) == ["block_main"]


def test_when_both_goal_sessions_share_a_kind_the_recorded_role_tells_them_apart():
    race = goal("10k")
    taper = RACE_WEEK - timedelta(weeks=1)
    wednesday, tuesday = taper + timedelta(days=2), taper + timedelta(days=1)
    days = hard_on(wednesday, tuesday)

    recorded, _ = suggest.plan(morning(wednesday, race, days, recorded_roles={tuesday: "upkeep"}))
    assert roles_left(recorded) == ["goal_main"]
    unrecorded, _ = suggest.plan(morning(wednesday, race, days))
    assert roles_left(unrecorded) == ["goal_upkeep"]


def test_the_role_of_a_recorded_day_comes_from_its_reasons_or_its_kind():
    def day(kind: str, *codes: str) -> dict:
        return {"kind": kind, "reasons": [{"code": code} for code in codes]}

    assert suggest.recorded_role(day("quality", "block_main", "preferred_day")) == "main"
    assert suggest.recorded_role(day("quality", "goal_main")) == "main"
    assert suggest.recorded_role(day("quality", "block_upkeep")) == "upkeep"
    assert suggest.recorded_role(day("quality", "goal_upkeep", "moved")) == "upkeep"
    assert suggest.recorded_role(day("long", "long_steady", "long_basis")) == "long"
    assert suggest.recorded_role(day("easy", "after_session")) is None
    assert suggest.recorded_role(day("rest", "possible_illness")) is None


def test_the_upkeep_a_profile_changed_is_recorded_as_the_upkeep():
    day = {"kind": "quality", "reasons": [{"code": "profile_upkeep", "block": "hills"}]}
    assert suggest.recorded_role(day) == "upkeep"
