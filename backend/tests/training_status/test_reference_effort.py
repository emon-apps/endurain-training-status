"""Which effort sets the level, and how the athlete can keep one out."""

from datetime import timedelta

import numpy as np

from modules.training_status import analysis, predict

from .helpers import TODAY, activity, computation, steady_history, track


def history_with_session(**fields):
    runs = steady_history()
    # the filter starts from the best of the first ten efforts, so the session must come after those
    earlier = [activity(TODAY - timedelta(days=101 + 2 * i), 900 + i, efforts={720: 4.0}) for i in range(11)]
    session = activity(TODAY - timedelta(days=3), 999, efforts={720: 4.6, 1200: 4.4, 120: 6.0}, **fields)
    return [*runs, *earlier, session]


def level_history(comp):
    return predict.track_level(comp.efforts(), comp.first_day.toordinal(), TODAY.toordinal())


def test_level_remembers_the_effort_that_set_it():
    current = level_history(computation(history_with_session())).days[-1]
    assert current.evidence.activity_id == 999
    assert current.evidence_day == (TODAY - timedelta(days=3)).toordinal()


def test_best_point_ignores_efforts_shorter_than_twelve_minutes():
    effort = predict.Effort(0, [(120.0, 6.0), (720.0, 4.6), (1200.0, 4.4)])
    level, seconds, _ = effort.best(0.07)
    assert seconds >= predict.MIN_EFFORT_S
    assert level == max(predict.implied_level(v, d, 0.07) for d, v in effort.points if d >= predict.MIN_EFFORT_S)
    assert predict.Effort(0, [(120.0, 6.0)]).best(0.07) is None


def test_ignored_session_no_longer_sets_the_level():
    kept = level_history(computation(history_with_session())).days[-1]
    dropped = level_history(computation(history_with_session(ignored=True))).days[-1]
    assert dropped.level < kept.level
    assert dropped.evidence is None or dropped.evidence.activity_id != 999


def test_fast_bout_start_is_counted_on_the_timer():
    t = track(1200)
    t.speed[900:960] = 6.0
    t.cad[900:960] = 190.0
    t.dist = np.cumsum(t.speed)
    # ten minutes of pause before the fast stretch
    paused = slice(300, 900)
    t.recorded[paused] = False
    for channel in (t.hr, t.speed, t.cad, t.ele, t.dist):
        channel[paused] = np.nan
    bouts = analysis.fast_bouts(t, 190.0, critical_speed=4.5)
    assert len(bouts) == 1
    assert 295 <= bouts[0]["start"] <= 305


def confirmed_race(days_ago: int, activity_id: int, minutes: float, speed: float, stopped_share: float = 0.0):
    return activity(
        TODAY - timedelta(days=days_ago),
        activity_id,
        minutes=minutes,
        distance=minutes * 60 * speed,
        is_race=True,
        stopped_share=stopped_share,
    )


def test_short_test_stopped_for_a_moment_leaves_the_level_alone():
    def last_level(*extra):
        return level_history(computation([*history_with_session(), *extra])).days[-1].level

    without = last_level()
    kept = last_level(confirmed_race(1, 998, 6.0, 5.0, stopped_share=0.029))
    stopped = last_level(confirmed_race(1, 998, 6.0, 5.0, stopped_share=0.031))
    assert without < kept
    assert stopped == without


def test_endurance_profile_reads_a_short_race_only_when_uninterrupted():
    half = confirmed_race(60, 997, 90.0, 21097.5 / 5400.0)

    def gamma(*extra):
        return predict.estimate_gamma(computation([*steady_history(), half, *extra]).efforts())

    alone = gamma()
    assert gamma(confirmed_race(1, 998, 361 / 60, 5.0, stopped_share=0.031)) == alone
    assert gamma(confirmed_race(1, 998, 361 / 60, 5.0, stopped_share=0.029))[0] != alone[0]
    # a feeding stop does not take a long race out of the profile
    assert gamma(confirmed_race(1, 998, 20.0, 4.5, stopped_share=0.2))[0] != alone[0]
