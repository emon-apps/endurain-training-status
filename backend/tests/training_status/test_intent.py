"""The state of mind of the week: it moves the raise of a usual week, and nothing else."""

from collections.abc import Callable
from datetime import date, timedelta

import pytest

from modules.training_status import suggest
from modules.training_status.suggest import Day, Suggestion, View

from .test_goal import RACE, RACE_WEEK, goal, morning, steady
from .test_suggest import EASY, MONDAY, view

INTENTS = ("maintain", "normal", "performance")
USUAL = 443.0  # one week of `steady`
RATES = {"maintain": suggest.MAINTAIN_RAISE, "normal": suggest.WEEK_RAISE, "performance": suggest.PERFORMANCE_RAISE}
# The week before `MONDAY` is the fourth of its block, read against its light target; the week before this one is
# the first of its block, read against the usual load.
SECOND = MONDAY + timedelta(weeks=1)


def held(start: date) -> dict[date, Day]:
    """Steady weeks with the third last one lighter: the last two are held."""
    return steady(start, scale=lambda d: 0.9 if start - timedelta(weeks=3) <= d < start - timedelta(weeks=2) else 1.0)


def last_weeks(start: date, weeks: int, scale: float) -> dict[date, Day]:
    """Steady weeks with the last ones cut to `scale` of themselves."""
    return steady(start, scale=lambda d: scale if d >= start - timedelta(weeks=weeks) else 1.0)


def targets(make: Callable[[str], View]) -> dict[str, tuple[float, dict]]:
    """The week's target and its reason in each state of mind, read on the view's own Monday."""
    out = {}
    for intent in INTENTS:
        v = make(intent)
        start = suggest.monday(v.day)
        out[intent] = suggest.week_target(v, start, suggest.countdown(v, start))
    return out


@pytest.mark.parametrize(("intent", "raised"), [("maintain", 0.0), ("normal", 0.05), ("performance", 0.10)])
def test_a_held_usual_week_is_raised_by_the_rate_of_its_state_of_mind(intent, raised):
    target, why = suggest.week_target(view(MONDAY, held(MONDAY), intent=intent), MONDAY)
    assert why == {"code": "usual", "usual": USUAL, "raised": pytest.approx(raised)}
    assert target == pytest.approx(USUAL * (1 + raised))


@pytest.mark.parametrize(
    ("intent", "rate"),
    [("maintain", suggest.MAINTAIN_RAISE), ("normal", suggest.WEEK_RAISE), ("performance", suggest.PERFORMANCE_RAISE)],
)
def test_a_half_held_usual_week_is_raised_by_half_the_rate_of_its_state_of_mind(intent, rate):
    # the last week at 0.9 of the usual one: halfway between not held (0.8) and held (1.0)
    assert suggest.block(SECOND - timedelta(weeks=1))[1] == 0
    days = last_weeks(SECOND, 1, 0.9)
    target, why = suggest.week_target(view(SECOND, days, intent=intent), SECOND)
    assert why == {"code": "usual", "usual": USUAL, "raised": pytest.approx(rate * 0.5)}
    assert target == pytest.approx(USUAL * (1 + rate * 0.5))
    if intent == "normal":
        last = sum(days[d].load for k in range(7, 0, -1) if (d := SECOND - timedelta(days=k)) in days)
        held = suggest.ramp(last / USUAL, 0.8, 1.0)
        assert 0 < held < 1
        assert target == USUAL * (1 + suggest.WEEK_RAISE * held)


def test_the_normal_week_is_the_same_number_as_without_a_state_of_mind():
    target, why = suggest.week_target(view(MONDAY, held(MONDAY), intent="normal"), MONDAY)
    assert (target, why) == suggest.week_target(view(MONDAY, held(MONDAY)), MONDAY)
    assert target == USUAL * (1 + 0.05)


@pytest.mark.parametrize("intent", INTENTS)
@pytest.mark.parametrize("week", [0, 1, 2])
def test_full_weeks_raise_a_week_of_the_first_three_of_its_block(week, intent):
    start = MONDAY + timedelta(weeks=week)
    assert suggest.block(start)[1] == week
    target, why = suggest.week_target(view(start, steady(start), intent=intent), start)
    assert why == {"code": "usual", "usual": USUAL, "raised": pytest.approx(RATES[intent])}
    assert target == pytest.approx(USUAL * (1 + RATES[intent]))


@pytest.mark.parametrize("intent", INTENTS)
def test_a_fourth_week_run_at_its_light_target_held_and_the_next_week_is_raised(intent):
    assert suggest.block(MONDAY - timedelta(weeks=1))[1] == suggest.BLOCK_WEEKS - 1
    days = last_weeks(MONDAY, 1, suggest.LIGHT_SHARE)
    target, why = suggest.week_target(view(MONDAY, days, intent=intent), MONDAY)
    assert why == {"code": "usual", "usual": USUAL, "raised": pytest.approx(RATES[intent])}
    assert target == pytest.approx(USUAL * (1 + RATES[intent]))


@pytest.mark.parametrize(
    ("start", "share"),
    [(MONDAY, suggest.LIGHT_SHARE / 2), (SECOND, suggest.LIGHT_SHARE)],
    ids=["fourth week at half its light target", "first week at the light share"],
)
def test_a_week_under_what_it_aimed_at_holds_back_the_raise(start, share):
    _, why = suggest.week_target(view(start, last_weeks(start, 1, share), intent="performance"), start)
    assert why == {"code": "usual", "usual": USUAL, "raised": 0.0}


def test_a_paused_week_in_between_leaves_each_week_read_against_its_own_place_in_the_block():
    # The paused week is left out: the last two weeks read are the third and the fourth of the block before.
    fourth = MONDAY - timedelta(weeks=1)
    pause = frozenset(MONDAY + timedelta(days=k) for k in range(7))
    days = last_weeks(MONDAY, 1, suggest.LIGHT_SHARE)
    assert suggest.block(fourth)[1] == suggest.BLOCK_WEEKS - 1
    _, why = suggest.week_target(view(SECOND, days, paused=pause), SECOND)
    assert why == {"code": "usual", "usual": USUAL, "raised": pytest.approx(suggest.WEEK_RAISE)}


TAPER_START = RACE_WEEK - timedelta(weeks=1)
SAME = {
    "monday_signals": lambda i: view(MONDAY, held(MONDAY), intent=i, monday_signals=["sleep_below_usual"]),
    "last_week_not_held": lambda i: view(SECOND, last_weeks(SECOND, 1, 0.7), intent=i),
    "whole_taper_week": lambda i: morning(TAPER_START, goal("marathon"), steady(TAPER_START), intent=i),
    "race_week": lambda i: morning(RACE_WEEK, goal("marathon"), steady(RACE_WEEK), intent=i),
}


@pytest.mark.parametrize("situation", SAME)
def test_the_state_of_mind_leaves_a_week_without_a_raise_as_it_is(situation):
    by_intent = targets(SAME[situation])
    assert by_intent["maintain"] == by_intent["normal"] == by_intent["performance"]


def test_the_return_cap_holds_whatever_the_state_of_mind():
    by_intent = targets(lambda i: view(MONDAY, last_weeks(MONDAY, 2, 0.5), intent=i))
    assert by_intent["normal"][1]["code"] == "gradual_return"
    assert by_intent["performance"] == by_intent["normal"]
    assert by_intent["maintain"][0] <= by_intent["normal"][0]


def test_a_week_whose_taper_starts_on_thursday_moves_by_its_days_before_the_taper_alone():
    race = goal("10k", day=RACE - timedelta(days=2))
    by_intent = targets(lambda i: morning(TAPER_START, race, steady(TAPER_START), intent=i))
    v = morning(TAPER_START, race, steady(TAPER_START))
    assert suggest.countdown(v, TAPER_START).first_taper_day.weekday() == 3
    assert {why["code"] for _, why in by_intent.values()} == {"taper"}
    low, mid, high = (by_intent[i][0] for i in INTENTS)
    assert low < mid < high
    assert mid - low == pytest.approx(3 / 7 * USUAL * 0.05)
    assert high - mid == pytest.approx(3 / 7 * USUAL * 0.05)


def fixed(s: Suggestion) -> tuple:
    """What a day holds apart from the minutes of an easy run."""
    if s.kind == "easy" and not s.optional:
        return s.day, s.kind, [r["code"] for r in s.reasons]
    return s.day, s.kind, s.optional, s.minutes, s.load, s.session, s.distance_km, s.km


def test_from_one_state_of_mind_to_another_only_the_easy_minutes_move():
    plans = {i: suggest.plan(view(MONDAY, held(MONDAY), intent=i)) for i in INTENTS}
    for i in INTENTS:
        plan, week = plans[i]
        assert [fixed(s) for s in plan.values()] == [fixed(s) for s in plans["normal"][0].values()]
        assert week["long_km"] == plans["normal"][1]["long_km"]
        for s in plan.values():
            if s.kind == "easy" and not s.optional:
                base = EASY[s.day.weekday()]
                assert suggest.EASY_SCALE[0] * base <= s.minutes <= suggest.EASY_SCALE[1] * base
                assert s.minutes <= suggest.EASY_MAX_MINUTES

    def easy_minutes(i: str) -> float:
        return sum(s.minutes for s in plans[i][0].values() if s.kind == "easy" and not s.optional)

    assert easy_minutes("maintain") < easy_minutes("normal") < easy_minutes("performance")


@pytest.mark.parametrize("intent", INTENTS)
def test_the_week_says_the_state_of_mind_it_was_planned_in(intent):
    _, week = suggest.plan(view(MONDAY, held(MONDAY), intent=intent))
    assert week["intent"] == intent


@pytest.mark.parametrize("intent", INTENTS)
def test_a_week_of_declared_pause_still_says_its_state_of_mind(intent):
    plan, week = suggest.plan(view(MONDAY, held(MONDAY), intent=intent, paused=frozenset({MONDAY})))
    assert {s.kind for s in plan.values()} == {"pause"}
    assert week["intent"] == intent


def test_the_week_is_planned_in_normal_without_a_state_of_mind():
    _, week = suggest.plan(view(MONDAY, held(MONDAY)))
    assert week["intent"] == "normal"


def ran(s: Suggestion) -> Day:
    """A suggested run as if it had been run as planned; a session stays a session."""
    high = 0.8 * s.load if s.kind == "quality" else 0.0
    km = s.km or 0.0
    return Day(s.day, s.load, high, 0.0, s.minutes, s.load, km, km, s.minutes)


def test_following_the_plan_in_maintain_never_aims_above_the_usual_week():
    days = steady(MONDAY)
    aimed = []
    for week in range(16):
        start = MONDAY + timedelta(weeks=week)
        plan, info = suggest.plan(view(start, days, intent="maintain"))
        aimed.append(info["target"])
        for s in plan.values():
            if s.kind in ("easy", "quality", "long") and not s.optional:
                days[s.day] = ran(s)
    assert max(aimed) <= 1.01 * USUAL, [round(t / USUAL, 3) for t in aimed]
