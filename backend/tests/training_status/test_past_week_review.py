"""A past week beside what its Monday suggested: kilometres, sessions and longest run."""

from datetime import timedelta
from typing import Any

import pytest

from modules.training_status import past_week, suggest
from modules.training_status.suggest import Day

from .test_suggest import MONDAY, view

# kind, estimated km, distance_km, optional; the days of the week as the Monday row lists them
Planned = tuple[str, float, float | None, bool]
USUAL: list[Planned] = [
    ("easy", 8.0, None, False),
    ("quality", 10.0, None, False),
    ("easy", 8.0, None, False),
    ("rest", 0.0, None, False),
    ("quality", 10.0, None, False),
    ("easy", 6.0, None, True),
    ("long", 16.0, 16.0, False),
]


def row(projected_km: float | None, days: list[Planned]) -> dict[str, Any]:
    """A Monday suggestion in the shape it is kept in."""
    week: dict[str, Any] = {"start": MONDAY.isoformat()}
    if projected_km is not None:
        week["projected_km"] = projected_km
    return {
        "week": week,
        "days": [
            {"day": (MONDAY + timedelta(days=i)).isoformat(), "kind": k, "km": km, "distance_km": dist, "optional": opt}
            for i, (k, km, dist, opt) in enumerate(days)
        ],
    }


def ran(weekday: int, km: float, longest: float | None = None, hard: bool = False) -> Day:
    """A day as `gather` leaves it: kilometres summed over the outings, the longest one apart."""
    return Day(
        MONDAY + timedelta(days=weekday),
        high=80.0 if hard else 0.0,
        run_minutes=km * 5.5,
        run_km=km,
        longest_km=km if longest is None else longest,
    )


def week(*runs: Day) -> list[Day]:
    by_day = {d.day: d for d in runs}
    return [by_day.get(MONDAY + timedelta(days=i)) or Day(MONDAY + timedelta(days=i)) for i in range(7)]


def as_run(s: suggest.Suggestion) -> Day:
    """The day run exactly as suggested; an optional day is left alone, the long run carries its blocks."""
    if s.optional or s.km is None or s.km == 0:
        return Day(s.day)
    return Day(
        s.day,
        high=80.0 if s.kind in ("quality", "long") else 0.0,
        run_minutes=s.minutes,
        run_km=s.km,
        longest_km=s.km,
    )


def test_a_week_run_as_suggested_matches_on_every_measure():
    plan, figures = suggest.plan(view(MONDAY))
    kept = {"week": figures, "days": [suggest.describe(s) for s in plan.values()]}
    assert [s.kind for s in plan.values()] == ["easy", "quality", "easy", "easy", "quality", "easy", "long"]
    saturday = plan[MONDAY + timedelta(days=5)]
    assert saturday.optional and saturday.km, "the optional day has kilometres the week must leave out"
    long_km = plan[MONDAY + timedelta(days=6)].distance_km

    out = past_week.review(kept, [as_run(s) for s in plan.values()], frozenset())

    assert out is not None
    assert out["km"]["done"] == pytest.approx(out["km"]["planned"])
    assert out["km"]["planned"] == figures["projected_km"]
    assert out["sessions"] == {"planned": 2, "done": 2}
    assert out["longest_km"] == {"planned": long_km, "done": long_km}


def test_an_optional_day_run_counts_as_done_only():
    runs = [ran(0, 8.0), ran(1, 10.0, hard=True), ran(2, 8.0), ran(4, 10.0, hard=True), ran(5, 6.0), ran(6, 16.0)]

    out = past_week.review(row(52.0, USUAL), week(*runs), frozenset())

    assert out is not None
    assert out["km"] == {"planned": 52.0, "done": pytest.approx(58.0)}


def test_two_outings_on_one_day_sum_their_km_and_keep_the_longer():
    runs = [ran(1, 8.0, hard=True), ran(2, 18.0, longest=12.0), ran(6, 10.0)]

    out = past_week.review(row(52.0, USUAL), week(*runs), frozenset())

    assert out is not None
    assert out["longest_km"] == {"planned": 16.0, "done": 12.0}
    assert out["km"]["done"] == pytest.approx(36.0)


def test_a_race_is_neither_a_session_nor_the_longest_run_but_its_km_count():
    planned: list[Planned] = [*USUAL[:4], ("easy", 6.0, None, False), ("long", 14.0, 14.0, False)]
    planned.append(("race", 21.1, 21.1, False))
    runs = [ran(1, 10.0, hard=True), ran(5, 14.0), ran(6, 21.3, hard=True)]

    out = past_week.review(row(67.1, planned), week(*runs), frozenset())

    assert out is not None
    assert out["sessions"] == {"planned": 1, "done": 1}
    assert out["longest_km"] == {"planned": 14.0, "done": 14.0}
    assert out["km"]["done"] == pytest.approx(45.3)


def test_without_a_long_run_offered_there_is_no_longest_run_to_compare():
    planned = [*USUAL[:6], ("easy", 10.0, None, False)]
    runs = [ran(1, 10.0, hard=True), ran(4, 10.0, hard=True), ran(6, 15.0)]

    out = past_week.review(row(46.0, planned), week(*runs), frozenset())

    assert out is not None
    assert out["longest_km"] is None
    assert out["sessions"] == {"planned": 2, "done": 2}
    assert out["km"] == {"planned": 46.0, "done": pytest.approx(35.0)}


def test_the_longest_run_short_of_the_long_one_is_not_taken_for_it():
    runs = [ran(1, 12.0, hard=True), ran(4, 10.0, hard=True), ran(6, 9.0)]

    out = past_week.review(row(52.0, USUAL), week(*runs), frozenset())

    assert out is not None
    assert out["sessions"] == {"planned": 2, "done": 2}
    assert out["longest_km"] == {"planned": 16.0, "done": 12.0}


def test_no_review_without_a_monday_row():
    assert past_week.review(None, week(ran(1, 10.0)), frozenset()) is None


def test_no_review_when_the_monday_row_is_a_pause():
    assert past_week.review(row(None, [("pause", 0.0, None, False)] * 7), week(ran(1, 10.0)), frozenset()) is None


def test_no_review_for_a_week_paused_from_wednesday_even_if_declared_after_monday():
    paused = frozenset(MONDAY + timedelta(days=i) for i in range(2, 7))

    assert past_week.review(row(52.0, USUAL), week(ran(0, 8.0), ran(1, 10.0, hard=True)), paused) is None


@pytest.mark.parametrize(("days", "expected"), [(2, False), (3, True)])
def test_a_week_is_mostly_paused_from_three_days(days: int, expected: bool):
    paused = {MONDAY + timedelta(days=6 - i) for i in range(days)} | {MONDAY - timedelta(days=1)}

    assert suggest.mostly_paused(MONDAY, paused) is expected


def test_past_weeks_leaves_out_a_mostly_paused_week():
    paused = frozenset(MONDAY - timedelta(days=7) + timedelta(days=i) for i in range(3))
    v = view(MONDAY, paused=paused)

    weeks = suggest.past_weeks(v, MONDAY, 2)

    assert [w[0].day for w in weeks] == [MONDAY - timedelta(days=14)]
