"""The balance card describes the last four weeks. It judges nothing while the easy threshold is a default."""

from datetime import timedelta

import numpy as np
import pytest

from modules.training_status import analysis, signal, status, suggest

from . import frozen
from .helpers import HR_MAX, TODAY, activity, computation, steady_history, track
from .test_suggest import MONDAY, routine, view

LEVEL = float(np.log(4.0))
GAMMA = 0.05


def balance_of(activities, easy_hr=None, level=LEVEL):
    comp = status.StatusComputation(list(activities), [], HR_MAX, "male", TODAY, easy_hr=easy_hr)
    comp.compute_loads()
    return comp.balance(comp.thresholds(level), level, GAMMA)


def critical_speed():
    return 1000.0 / balance_of(steady_history())["critical_pace"]


def test_held_speed_needs_ten_seconds_in_a_row():
    values = np.full(60, 3.0)
    values[10:19] = 6.0
    values[30:40] = 6.0
    held = signal.sustained(values, 10, 0)
    assert held[10:19].max() == 3.0
    assert (held[30:40] == 6.0).all()
    assert held[29] == 3.0 and held[40] == 3.0


def test_held_speed_forgives_a_short_dip_only():
    values = np.full(80, 3.0)
    values[10:30] = 6.0
    values[18:21] = 4.0
    values[50:70] = 6.0
    values[58:62] = 4.0
    held = signal.sustained(values, 10, 3)
    assert (held[10:30] == 6.0).all()
    assert held[58:62].max() < 6.0


def test_held_speed_at_the_end_of_a_recording():
    values = np.full(30, 3.0)
    values[25:] = 6.0
    assert signal.sustained(values, 10, 3).max() == 3.0


def test_a_gps_jump_is_not_fast_running():
    recording = track(1200)
    recording.speed[300:305] = 9.0
    recording.speed[600:630] = 5.0
    recording.cad[600:630] = 185.0
    recording.dist = np.cumsum(recording.speed)
    result = analysis.analyse(recording, HR_MAX)
    assert {b: sec for b, sec in result.fast_seconds.items() if b > 30} == {50: 30}


def test_fast_stretches_match_the_seconds_kept_by_the_analysis():
    recording = track(1200)
    recording.speed[600:630] = 5.0
    recording.speed[800:806] = 5.0
    recording.cad[600:630] = 185.0
    recording.dist = np.cumsum(recording.speed)
    bouts = analysis.fast_bouts(recording, HR_MAX, 4.0)
    assert [(b["start"], b["seconds"]) for b in bouts] == [(600, 30)]
    seconds, _ = status.fast_work(analysis.analyse(recording, HR_MAX).fast_seconds, 4.0)
    assert seconds == 30


def test_a_walk_is_not_stored_and_a_slow_jog_is():
    assert analysis.analyse(track(1200, speed=1.9), HR_MAX).fast_seconds == {}
    assert set(analysis.analyse(track(1200, speed=2.1), HR_MAX).fast_seconds) == {21}


REPETITION = 1000 / 310  # 5'10 per km


def repetitions_at_5_10():
    """Six times three minutes at 5'10 per km, two minutes jogged between, ten minutes each side at 5'57."""
    speeds = [np.full(600, 2.8)]
    for _ in range(6):
        speeds += [np.full(180, REPETITION), np.full(120, 2.5)]
    speeds.append(np.full(600, 2.8))
    recording = track(sum(len(x) for x in speeds), hr=130.0)
    recording.speed = np.concatenate(speeds)
    recording.dist = np.cumsum(recording.speed)
    return recording


def replayed(critical_speed):
    """The session on Tuesday read by a runner of that 30-minute speed: its analysis, its day, and Thursday's plan.

    The runner runs on Tuesdays, Thursdays and Sundays, so Thursday is the day left for a session not yet run. The
    heart rate stays under the easy threshold, so only the fast running can make the day a session.
    """
    tuesday, thursday = MONDAY + timedelta(days=1), MONDAY + timedelta(days=3)
    result = analysis.analyse(repetitions_at_5_10(), HR_MAX)
    item = frozen.as_activity(result, tuesday)
    part = computation([item], today=tuesday).split(item, {"lt1_hr": 150.0}, critical_speed)
    day = suggest.gather([item], {item.activity_id: {**part, "load": item.trimp}}, thursday)[tuesday]
    days = {d: x for d, x in routine(MONDAY).items() if d.weekday() in (1, 3, 6)} | {tuesday: day}
    plan, _ = suggest.plan(view(thursday, days, runs_per_week=3))
    return result, day, plan


def test_the_session_is_held_long_enough_to_count_before_any_floor():
    bouts = analysis.fast_bouts(repetitions_at_5_10(), HR_MAX, 3.15)
    assert [b["seconds"] for b in bouts] == [180] * 6


def test_repetitions_just_above_a_slow_runner_s_30_minute_speed_are_kept():
    result, _, _ = replayed(3.15)
    assert status.fast_work(result.fast_seconds, 3.15)[0] == 1080


def test_repetitions_just_above_a_slow_runner_s_30_minute_speed_make_a_session():
    _, day, _ = replayed(3.15)
    assert day.fast == 1080
    assert day.hard


def test_a_session_run_by_a_slow_runner_is_not_proposed_again_two_days_later():
    _, _, plan = replayed(3.15)
    assert [s.kind for s in plan.values() if s.kind == "quality"] == []


def test_the_same_session_is_easy_running_for_a_faster_runner():
    result, day, plan = replayed(4.3)
    assert status.fast_work(result.fast_seconds, 4.3) == (0, 0.0)
    assert status.fast_weighted(result.fast_seconds, 4.3) == 0.0
    assert day.fast == 0.0
    assert not day.hard
    assert [s.kind for s in plan.values() if s.kind == "quality"] == ["quality"]


def test_speed_held_far_above_the_reference_does_not_count():
    seconds, metres = status.fast_work({45: 60, 85: 20}, 4.0)
    assert seconds == 60
    assert metres == pytest.approx(30.0)
    assert status.fast_work({45: 60}, None) == (0, 0.0)


def test_other_sports_stay_out_of_the_balance():
    runs = steady_history()
    alone = balance_of(runs)
    skate = [activity(TODAY - timedelta(days=i), 9000 + i, sport="other", bpm=110) for i in range(1, 20, 3)]
    mixed = balance_of([*runs, *skate])
    assert mixed["total"] == pytest.approx(alone["total"])
    assert mixed["sessions"] == alone["sessions"]
    assert mixed["parts"]["low"]["share"] == pytest.approx(alone["parts"]["low"]["share"])
    assert alone["other_share"] == 0.0
    assert 0 < mixed["other_share"] < 0.5


def test_sessions_are_runs_and_a_multisport_file_is_one():
    runs = steady_history()
    count = sum(balance_of(runs)["sessions"].values())
    extra = [
        activity(TODAY, 9001, sport="cycling"),
        activity(TODAY, 9002, source="multi.fit"),
        activity(TODAY, 9003, source="multi.fit"),
    ]
    assert sum(balance_of([*runs, *extra])["sessions"].values()) == count + 1


def test_a_multisport_session_is_judged_on_all_its_running():
    speed = round(critical_speed() * 10) + 5
    halves = [activity(TODAY, 9001 + i, source="multi.fit", fast_seconds={speed: 80}) for i in range(2)]
    assert balance_of([*steady_history(), *halves])["sessions"]["anaerobic"] == 1
    assert balance_of([*steady_history(), halves[0]])["sessions"]["anaerobic"] == 0


def test_default_threshold_gives_a_range_and_no_verdict():
    runs = [activity(a.day, a.activity_id, hr_seconds={135: 1800, 150: 600, 154: 600}) for a in steady_history()]
    balance = balance_of(runs)
    low, high = balance["parts"]["low"], balance["parts"]["high"]
    assert balance["easy_hr_entered"] is False
    assert balance["verdict"] is None
    assert low["share_low"] < low["share"] < low["share_high"]
    assert high["share_low"] == pytest.approx(1 - low["share_high"])
    assert high["share_high"] == pytest.approx(1 - low["share_low"])
    assert low["share"] + high["share"] == pytest.approx(1.0)
    assert "advice" not in balance and "state" not in low


@pytest.mark.parametrize(
    ("easy_hr", "verdict"),
    [(170, "mostly_easy"), (155, "mixed"), (140, "much_sustained")],
)
def test_entered_threshold_gives_a_statement_without_range(easy_hr, verdict):
    runs = [activity(a.day, a.activity_id, hr_seconds={135: 1800, 150: 600, 165: 600}) for a in steady_history()]
    balance = balance_of(runs, easy_hr=easy_hr)
    assert balance["easy_hr_entered"] is True
    assert balance["easy_hr"] == easy_hr
    assert balance["parts"]["low"]["share_low"] is None
    assert balance["verdict"] == verdict


@pytest.mark.parametrize("easy_hr", [40, 185])
def test_implausible_threshold_is_ignored(easy_hr):
    balance = balance_of(steady_history(), easy_hr=easy_hr)
    assert balance["easy_hr_entered"] is False
    assert balance["easy_hr"] == pytest.approx(balance_of(steady_history())["easy_hr"])


def clearly_fast() -> int:
    """A speed bin fast enough to count in full."""
    return round(critical_speed() * (1 + status.FAST_FULL_GAIN) * 10) + 2


def test_fast_seconds_weigh_by_how_much_faster_they_are():
    # 5 % faster than 4 m/s counts for half, 12.5 % in full, the 30-minute speed itself not at all
    assert status.fast_weighted({42: 60, 45: 20, 40: 100}, 4.0) == pytest.approx(50.0)
    assert status.fast_weighted({42: 60}, None) == 0.0


def test_a_tempo_a_little_too_fast_weighs_little():
    tempo = round(critical_speed() * 1.02 * 10)
    runs = [activity(TODAY - timedelta(days=i), 9000 + i, fast_seconds={tempo: 1200}) for i in (3, 10)]
    fast = balance_of(steady_history() + runs)["parts"]["fast"]
    assert fast["plain_minutes"] == pytest.approx(40)
    assert fast["minutes"] < 10


def test_fast_minutes_against_the_months_before():
    speed = clearly_fast()
    runs = [
        activity(a.day, a.activity_id, fast_seconds={speed: 120 if (TODAY - a.day).days < 28 else 60})
        for a in steady_history(every=1)
    ]
    fast = balance_of(runs)["parts"]["fast"]
    assert fast["minutes"] == pytest.approx(28 * 2)
    assert fast["usual_minutes"] == pytest.approx(28 * 1)
    assert fast["usual_weeks"] == 36


def test_a_quiet_summer_does_not_become_the_habit():
    speed = clearly_fast()
    runs = [
        activity(a.day, a.activity_id, fast_seconds={speed: 60} if (TODAY - a.day).days >= 112 else {})
        for a in steady_history(days=500, every=1)
    ]
    fast = balance_of(runs)["parts"]["fast"]
    # twelve weeks without fast running, ten four-week blocks with 28 minutes each, over thirteen blocks
    assert fast["usual_weeks"] == 52
    assert fast["usual_minutes"] == pytest.approx(28 * 10 / 13)


def test_fast_work_has_no_usual_value_on_a_short_history():
    fast = balance_of(steady_history(days=60))["parts"]["fast"]
    assert fast["minutes"] == 0
    assert fast["usual_minutes"] is None


def test_no_level_no_fast_figure():
    fast = balance_of(steady_history(), level=None)["parts"]["fast"]
    assert fast == {"minutes": None, "usual_minutes": None, "plain_minutes": None, "usual_weeks": None}


def test_a_run_without_heart_rate_splits_its_load_by_pace():
    # Heart rate rises 30 bpm per m/s, so 3.0 m/s is easy and 4.2 m/s is well above 150.
    blocks = [[10.0, 2.8, 130.0, None], [30.0, 3.8, 160.0, None], [50.0, 3.3, 145.0, None], [40.0, 2.8, 130.0, None]]
    history = steady_history(blocks=blocks)[:-1]
    tempo = activity(TODAY, 9999, hr_source="none", hr_score=0.0, hr_seconds={}, gap_seconds={30: 1800, 42: 1200})
    comp = status.StatusComputation([*history, tempo], [], HR_MAX, "male", TODAY, easy_hr=150)
    comp.compute_loads()
    assert tempo.method == "pace"
    thresholds = comp.thresholds(LEVEL)
    part = comp.split(tempo, thresholds, None)
    assert part["low"] > 0 and part["high"] > 0
    assert part["low"] + part["high"] == pytest.approx(tempo.trimp)
    zones = comp.intensity(thresholds, 1)["seconds"]
    assert zones[1] + zones[2] >= 1200
