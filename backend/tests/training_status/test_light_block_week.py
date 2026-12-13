"""Which week of the cycle is the light one, on the way to a race or without one."""

from datetime import date

import pytest

from modules.training_status import suggest
from modules.training_status.suggest import View

from .test_goal import LEVEL, RACES, goal

READ_ON = date(2026, 12, 14)  # a Monday


def countdown(kind: str, race: date, start: date) -> suggest.Countdown:
    c = suggest.countdown(View(READ_ON, {}, [], goal=goal(kind, race), races=RACES, level=LEVEL), start)
    assert c is not None
    return c


@pytest.mark.parametrize("start", [date(2026, 10, 26), date(2027, 1, 18)])
def test_a_fourth_week_without_a_race_is_the_light_one(start):
    assert suggest.fourth_week(start)
    assert suggest.light_block_week(start, None)


@pytest.mark.parametrize("start", [date(2026, 10, 5), date(2026, 12, 14), date(2027, 2, 8)])
def test_a_week_that_is_not_a_fourth_one_is_not_light(start):
    assert not suggest.fourth_week(start)
    assert not suggest.light_block_week(start, None)


@pytest.mark.parametrize(
    ("kind", "race", "start", "phase"),
    [
        ("marathon", date(2027, 4, 25), date(2027, 4, 12), "taper"),
        ("10k", date(2027, 3, 21), date(2027, 3, 15), "race"),
    ],
)
def test_a_fourth_week_of_the_taper_or_of_the_race_is_not_light(kind, race, start, phase):
    c = countdown(kind, race, start)
    assert suggest.fourth_week(start)
    assert c.phase == phase
    assert not suggest.light_block_week(start, c)


def test_a_fourth_week_just_before_the_taper_stays_full():
    start = date(2027, 2, 15)
    c = countdown("half", date(2027, 3, 7), start)
    assert suggest.fourth_week(start)
    assert c.phase == "specific"
    assert not suggest.light_block_week(start, c)


@pytest.mark.parametrize(
    ("kind", "race", "start"),
    [("half", date(2027, 3, 7), date(2027, 1, 18)), ("marathon", date(2027, 4, 25), date(2027, 3, 15))],
)
def test_a_specific_fourth_week_further_from_the_taper_is_light(kind, race, start):
    c = countdown(kind, race, start)
    assert suggest.fourth_week(start)
    assert c.phase == "specific"
    assert suggest.light_block_week(start, c)
