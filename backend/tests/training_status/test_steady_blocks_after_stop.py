"""Steady blocks right after a stop are left out: the heart rate is still low for a few minutes."""

import numpy as np

from modules.training_status import hrspeed, quality
from modules.training_status.track import Track

from .helpers import track

HR_MAX = 190.0
# Grid starts of a 40 minute run: 480, 600, ..., 2160.
ALL = list(range(480, 2161, 120))


def run() -> Track:
    t = track(2400)
    # A wobble, so that a speed change at a stop does not make the heart rate look frozen.
    t.hr = 140.0 + 3 * np.sin(np.arange(t.n) / 20)
    return t


def stand_still(t: Track, start: int, end: int) -> Track:
    t.speed[start:end] = 0.0
    t.cad[start:end] = 0.0
    t.dist = np.cumsum(t.speed)
    return t


def pause_watch(t: Track, start: int, end: int) -> Track:
    for name in ("hr", "speed", "dist", "ele", "cad", "temp"):
        getattr(t, name)[start:end] = np.nan
    t.recorded[start:end] = False
    return t


def starts(t: Track) -> list[int]:
    return [round(b.elapsed_min * 60) for b in hrspeed.steady_blocks(t, quality.assess(t, HR_MAX))]


def test_a_run_without_a_stop_keeps_every_block():
    assert starts(run()) == ALL


def test_no_block_starts_within_four_minutes_of_standing_still():
    # Stopped from 1230 to 1290: 1200 holds the stop, 1320 and 1440 start 30 and 150 s after it.
    assert starts(stand_still(run(), 1230, 1290)) == [480, 600, 720, 840, 960, 1080, *range(1560, 2161, 120)]


def test_no_block_starts_within_four_minutes_of_a_watch_pause():
    assert starts(pause_watch(run(), 1230, 1290)) == [480, 600, 720, 840, 960, 1080, *range(1560, 2161, 120)]


def test_a_block_starting_exactly_four_minutes_after_a_stop_is_kept():
    # Stopped from 1260 to 1320: 1560 starts 240 s after it.
    assert starts(stand_still(run(), 1260, 1320)) == [480, 600, 720, 840, 960, 1080, *range(1560, 2161, 120)]


def test_a_short_stop_only_loses_the_block_it_falls_in():
    assert starts(stand_still(run(), 1230, 1250)) == [a for a in ALL if a != 1200]


def test_a_block_starting_one_second_short_of_four_minutes_after_a_stop_is_left_out():
    # Stopped from 1261 to 1321: 1560 starts 239 s after it.
    assert starts(stand_still(run(), 1261, 1321)) == [480, 600, 720, 840, 960, 1080, *range(1680, 2161, 120)]


def test_standing_still_for_thirty_seconds_is_a_stop():
    # 1440 starts 120 s after the stop and does not hold it.
    assert 1440 not in starts(stand_still(run(), 1290, 1320))


def test_standing_still_for_twenty_nine_seconds_is_not_a_stop():
    assert 1440 in starts(stand_still(run(), 1291, 1320))


def test_a_minute_without_heart_rate_while_running_is_not_a_stop():
    t = run()
    t.hr[1230:1290] = np.nan
    assert starts(t) == [a for a in ALL if a != 1200]
