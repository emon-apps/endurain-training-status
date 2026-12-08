"""Fast laps of a run the watch did not label."""

import numpy as np
import pytest

from modules.training_status import laps

from .helpers import track


def test_flat_lap_keeps_its_own_speed():
    run = track(600, speed=4.0)
    assert laps.flat_speeds(run, [(0, 300, 1200.0, 300.0)]) == [pytest.approx(4.0)]


def test_uphill_lap_is_worth_more_than_its_speed():
    run = track(600, speed=3.0)
    run.ele = 100.0 + 0.05 * run.dist
    (speed,) = laps.flat_speeds(run, [(100, 500, 1200.0, 400.0)])
    assert speed > 3.3


def test_watch_pause_does_not_speed_up_a_flat_lap():
    run = track(300, speed=4.0)
    run.speed[135:165] = np.nan
    assert laps.flat_speeds(run, [(0, 300, 4.0 * 270, 270.0)]) == [pytest.approx(4.0)]


def test_watch_pause_leaves_the_uphill_factor_unchanged():
    steady = track(600, speed=3.0)
    steady.ele = 100.0 + 0.05 * steady.dist
    paused = track(600, speed=3.0)
    paused.ele = 100.0 + 0.05 * paused.dist
    paused.speed[285:315] = np.nan
    lap = [(100, 500, 3.0 * 370, 370.0)]
    assert laps.flat_speeds(paused, lap) == [pytest.approx(laps.flat_speeds(steady, lap)[0])]


def test_lap_outside_the_recording_has_no_speed():
    run = track(600, speed=3.0)
    assert laps.flat_speeds(run, [(700, 900, 600.0, 200.0), (0, 300, 0.0, 300.0)]) == [None, None]


def test_fast_from_95_percent_of_the_hour_speed_and_50_metres():
    hour = 4.0
    assert laps.is_fast(3.8, 400.0, hour)
    assert not laps.is_fast(3.79, 400.0, hour)
    assert laps.is_fast(5.0, 50.0, hour)
    assert not laps.is_fast(5.0, 49.0, hour)
    assert not laps.is_fast(None, 400.0, hour)


def test_status_context_carries_the_level_of_each_day():
    from modules.training_status import service

    from . import histories

    _, _, context = service.compute_status(histories.constant(), [], 190.0, "age", "female", histories.END)
    assert context["levels"][histories.END.toordinal()] == pytest.approx(np.log(context["critical_speed"]), abs=0.2)
