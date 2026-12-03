"""Short repetitions the watch labelled count towards a session, even where the speed never shows them."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from modules.training_status import analysis, suggest
from modules.training_status.suggest import Day

from .helpers import activity

MONDAY = date(2026, 11, 30)


def lap(intensity: str | None, timer: float | Decimal | None, elapsed: float | Decimal | None = None):
    return SimpleNamespace(intensity=intensity, total_timer_time=timer, total_elapsed_time=elapsed)


def hill_session() -> list[SimpleNamespace]:
    reps = [lap("active" if i % 2 == 0 else "recovery", Decimal("40.0")) for i in range(15)]
    return [lap("warmup", 1500.0), *reps, lap("cooldown", 600.0)]


def test_eight_hill_repetitions_of_forty_seconds_make_320_seconds():
    assert analysis.repetition_seconds(hill_session()) == pytest.approx(320.0)


def test_strides_between_recoveries_are_counted():
    strides = [lap("active" if i % 2 == 0 else "recovery", 15.0 if i % 2 == 0 else 60.0) for i in range(11)]
    assert analysis.repetition_seconds([lap("warmup", 900.0), *strides]) == pytest.approx(90.0)


def test_active_laps_without_a_recovery_beside_them_are_not_repetitions():
    blocks = [lap("warmup", 600.0), *[lap("active", 300.0) for _ in range(8)], lap("cooldown", 300.0)]
    assert analysis.repetition_seconds(blocks) == 0.0


def test_unlabelled_laps_or_none_make_nothing():
    assert analysis.repetition_seconds([lap(None, 300.0) for _ in range(5)]) == 0.0
    assert analysis.repetition_seconds([]) == 0.0


def test_an_interval_next_to_a_rest_counts_on_either_side():
    assert analysis.repetition_seconds([lap("interval", 60.0), lap("rest", 90.0)]) == pytest.approx(60.0)
    assert analysis.repetition_seconds([lap("rest", 90.0), lap("interval", 60.0)]) == pytest.approx(60.0)
    assert analysis.repetition_seconds([lap("rest", 90.0), lap("warmup", 30.0), lap("interval", 60.0)]) == 0.0


def test_the_elapsed_time_stands_in_for_a_missing_timer():
    assert analysis.repetition_seconds([lap("active", None, Decimal("45.5")), lap("recovery", 60.0)]) == 45.5


def test_hill_repetitions_make_a_session_the_speed_missed():
    assert Day(MONDAY, high=32.6, fast=29.0, repetitions=320.0).hard


def test_strides_after_an_easy_run_are_not_a_session():
    assert not Day(MONDAY, high=0.0, fast=0.0, repetitions=90.0).hard


def test_fast_running_and_repetitions_are_not_added():
    assert Day(MONDAY, fast=200.0, repetitions=200.0).score == pytest.approx(200.0 / suggest.SESSION_FAST_S)
    assert Day(MONDAY, fast=250.0, repetitions=100.0).score == pytest.approx(250.0 / suggest.SESSION_FAST_S)


def test_gathered_repetitions_reach_the_day_and_its_rating():
    hills = activity(MONDAY, 1, minutes=45.0, repetition_seconds=320.0, rpe=0.7)
    day = suggest.gather([hills], {1: {"load": 60.0, "high": 32.6, "fast_seconds": 29.0}}, date(2026, 12, 1))[MONDAY]
    assert day.repetitions == pytest.approx(320.0)
    assert day.hard
    assert day.rated is not None
    assert day.rated.score == pytest.approx(32.6 / suggest.SESSION_HIGH + 320.0 / suggest.SESSION_FAST_S)


def test_repetitions_of_two_outings_on_one_day_add_up():
    outings = [activity(MONDAY, i, minutes=30.0, repetition_seconds=160.0) for i in (1, 2)]
    parts = {i: {"load": 30.0, "high": 0.0, "fast_seconds": 0.0} for i in (1, 2)}
    day = suggest.gather(outings, parts, date(2026, 12, 1))[MONDAY]
    assert day.repetitions == pytest.approx(320.0)
    assert day.hard


def long_steady_runs() -> list[list[SimpleNamespace]]:
    """The long runs with blocks at marathon pace the app sends to the watch, one per week of the form."""
    recovery = suggest.LONG_RECOVERIES["steady"]
    runs = []
    for reps, seconds in suggest.LONG_BLOCKS["steady"]:
        blocks = [lap("active", seconds)]
        for _ in range(reps - 1):
            blocks += [lap("recovery", recovery), lap("active", seconds)]
        runs.append([lap("warmup", 1800.0), *blocks, lap("cooldown", 1800.0)])
    return runs


@pytest.mark.parametrize("laps", long_steady_runs(), ids=["2x600", "2x720"])
def test_the_blocks_of_a_long_run_are_not_short_repetitions(laps):
    assert analysis.repetition_seconds(laps) == 0.0
    long_run = activity(MONDAY, 1, minutes=100.0, repetition_seconds=analysis.repetition_seconds(laps))
    day = suggest.gather([long_run], {1: {"load": 120.0, "high": 20.0, "fast_seconds": 0.0}}, date(2026, 12, 1))
    assert not day[MONDAY].hard


def test_a_repetition_cut_in_two_laps_counts_whole():
    assert analysis.repetition_seconds([lap("active", 100.0), lap("active", 80.0), lap("recovery", 90.0)]) == 180.0


def test_a_block_cut_by_the_kilometre_laps_is_one_long_block():
    block = [lap("active", 275.0), lap("active", 205.0), lap("active", 120.0), lap("rest", 120.0)]
    assert analysis.repetition_seconds(block) == 0.0


def test_a_run_starting_with_work_counts_its_first_block_only_beside_a_recovery():
    assert analysis.repetition_seconds([lap("active", 120.0), lap("warmup", 600.0), lap("recovery", 60.0)]) == 0.0
    assert analysis.repetition_seconds([lap("active", 120.0), lap("recovery", 60.0)]) == 120.0


def test_repetitions_outside_running_do_not_make_a_session():
    ride = activity(MONDAY, 1, minutes=60.0, sport="cycling", repetition_seconds=320.0)
    day = suggest.gather([ride], {1: {"load": 50.0, "high": 0.0, "fast_seconds": 0.0}}, date(2026, 12, 1))[MONDAY]
    assert day.repetitions == 0.0
    assert not day.hard


def test_repetitions_are_not_weighted_by_the_gps():
    hills = activity(MONDAY, 1, minutes=45.0, speed_score=0.5, repetition_seconds=320.0)
    day = suggest.gather([hills], {1: {"load": 60.0, "high": 0.0, "fast_seconds": 400.0}}, date(2026, 12, 1))[MONDAY]
    assert day.fast == 0.0
    assert day.repetitions == pytest.approx(320.0)
    assert day.hard
