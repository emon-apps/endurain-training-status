"""The level and its range: what moves them and what does not."""

from datetime import timedelta

import numpy as np
import pytest

from modules.training_status.engine import efforts, load, predict, quality, status

from .helpers import TODAY, activity, computation, steady_history, track

GAMMA = 0.07
SPEED = 4.0  # one-hour speed of the synthetic athlete, m/s


def race(day: int, speed: float = SPEED, seconds: float = 3600.0, **fields) -> predict.Effort:
    return predict.Effort(day, [(seconds, speed)], race=True, confirmed=True, **fields)


def session(day: int, speed: float, seconds: float = 1200.0, maximal: bool = False) -> predict.Effort:
    return predict.Effort(day, [(seconds, speed)], maximal={seconds} if maximal else set())


def loads(daily: list[float]) -> tuple[np.ndarray, np.ndarray]:
    daily = np.array(daily, dtype=float)
    return load.ewma(daily, 42), daily


def levels(efforts_, daily: list[float]) -> list[predict.DayLevel]:
    return predict.run_filter(efforts_, GAMMA, 0, len(daily) - 1, *loads(daily))


def test_race_time_matches_the_curve_by_hand():
    level = float(np.log(SPEED))
    assert predict.race_time(level, SPEED * 3600, GAMMA) == pytest.approx(3600, abs=0.5)
    # 20 minutes: speed is the one-hour speed times the ratio of the two points of the curve
    ratio = (1 - GAMMA * np.log(1200 / 360)) / (1 - GAMMA * np.log(3600 / 360))
    assert predict.race_time(level, SPEED * ratio * 1200, GAMMA) == pytest.approx(1200, abs=0.5)


def test_level_holds_for_six_weeks_on_half_the_load():
    days = levels([race(200)], [100.0] * 201 + [50.0] * predict.REDUCED_GRACE_DAYS)
    assert days[-1].level == pytest.approx(days[200].level)


def test_half_the_load_widens_the_slow_side_only():
    reduced = levels([race(200)], [100.0] * 201 + [50.0] * 42)[-1]
    steady = levels([race(200)], [100.0] * 243)[-1]
    assert reduced.sd < steady.sd
    assert reduced.sd_slow > steady.sd_slow == pytest.approx(steady.sd)


def test_training_less_than_at_the_last_race_stops_the_fast_side():
    days = levels([race(200)], [100.0] * 201 + [50.0] * 600)
    # nothing lost yet: the athlete is taken to be no better than on race day
    assert days[260].sd == 0
    # afterwards the fast side reaches back to the level of race day and no further
    assert days[-1].sd * predict.BAND_Z == pytest.approx(days[200].level - days[-1].level)
    more = levels([race(200)], [100.0] * 201 + [120.0] * 100)[-1]
    assert more.sd > 0.03


def test_long_reduced_load_costs_a_little_and_no_more_than_the_cap():
    days = levels([race(200)], [100.0] * 201 + [50.0] * 600)
    # the usual load takes some five weeks to settle under 70 %, then six weeks pass before anything is lost
    assert days[277].level == pytest.approx(days[200].level)
    # five months on half the load cost about 2 %
    assert 0.015 < days[200].level - days[350].level < 0.025
    assert days[200].level - days[-1].level == pytest.approx(predict.REDUCED_CAP)


def test_level_only_falls_after_ten_days_of_rest():
    days = levels([race(200)], [100.0] * 201 + [0.0] * 200)
    assert days[209].level == pytest.approx(days[200].level)
    # three weeks off cost close to 3 %, six weeks 8 %
    assert days[200].level - days[221].level == pytest.approx(0.03, abs=0.004)
    assert days[200].level - days[242].level == pytest.approx(0.08, abs=0.004)
    assert days[200].level - days[-1].level == pytest.approx(predict.STOP_CAP)


def test_level_stops_falling_when_training_resumes():
    days = levels([race(200)], [100.0] * 201 + [0.0] * 30 + [100.0] * 60)
    assert days[-1].level == pytest.approx(days[245].level)
    assert days[-1].level < days[200].level


def test_submaximal_effort_raises_the_level_without_narrowing_the_fast_side():
    faster = SPEED * 1.15
    days = levels([race(200), session(300, faster)], [100.0] * 320)
    before, after = days[299], days[300]
    assert before.level < after.level == pytest.approx(predict.implied_level(faster, 1200.0, GAMMA))
    assert after.sd == pytest.approx(float(np.hypot(before.sd, predict.DRIFT)))
    assert after.sd_slow <= predict.SIGMA_EFFORT
    assert after.evidence_day == 300


def test_all_out_effort_narrows_both_sides_but_not_to_a_race():
    faster = SPEED * 1.15
    before = levels([race(200)], [100.0] * 320)[300]
    after = levels([race(200), session(300, faster, maximal=True)], [100.0] * 320)[300]
    assert before.level < after.level < predict.implied_level(faster, 1200.0, GAMMA)
    assert after.sd < before.sd
    assert after.sd > 0.015


def test_training_effort_below_the_level_only_bounds_the_slow_side():
    plain = levels([race(200)], [100.0] * 500)[-1]
    # 20 minutes at a speed worth 2 % less than the level, long after the race
    speed = SPEED * 0.98 * predict.endurance_ratio(1200.0, GAMMA)
    close = levels([race(200), session(499, speed)], [100.0] * 500)[-1]
    assert (close.level, close.sd) == (plain.level, plain.sd)
    assert close.sd_slow < plain.sd_slow
    assert close.sd_slow >= predict.SIGMA_EFFORT
    easy = levels([race(200), session(499, speed * 0.7)], [100.0] * 500)[-1]
    assert easy.sd_slow == plain.sd_slow


def test_unconfirmed_race_never_lowers_the_level():
    detected = predict.Effort(300, [(3600.0, SPEED * 0.9)], race=True, confirmed=False)
    plain = levels([race(200)], [100.0] * 320)[-1]
    assert levels([race(200), detected], [100.0] * 320)[-1].level == plain.level
    confirmed = race(300, SPEED * 0.9)
    assert levels([race(200), confirmed], [100.0] * 320)[-1].level < plain.level


def test_hilly_race_never_lowers_the_level():
    plain = levels([race(200)], [100.0] * 320)[-1]
    assert levels([race(200), race(300, SPEED * 0.9, flat=False)], [100.0] * 320)[-1].level == plain.level


def test_race_shorter_than_twelve_minutes_is_ignored():
    plain = levels([race(200)], [100.0] * 320)[-1]
    short = levels([race(200), race(300, SPEED * 1.3, seconds=600.0)], [100.0] * 320)[-1]
    assert short.level == plain.level


def test_range_holds_the_prediction_and_respects_the_floor():
    history = predict.LevelHistory(GAMMA, True, levels([race(200)], [100.0] * 202), gamma_sd=0.0)
    fresh = history.days[-1]
    previous = 0.0
    for name, (fast, slow) in predict.RANGE_FLOOR.items():
        seconds, low, high = predict.race_prediction(fresh, name, history)
        assert low <= seconds * (1 - fast) and high >= seconds * (1 + slow)
        assert np.isfinite([seconds, low, high]).all()
        assert high / low > previous
        previous = high / low


def test_range_widens_with_the_age_of_the_reference():
    history = predict.LevelHistory(GAMMA, True, levels([race(200)], [100.0] * 500), gamma_sd=0.01)
    _, low_fresh, high_fresh = predict.race_prediction(history.days[201], "10k", history)
    _, low_old, high_old = predict.race_prediction(history.days[-1], "10k", history)
    assert high_old / low_old > high_fresh / low_fresh


def test_endurance_profile_adds_nothing_at_the_duration_of_the_reference():
    assert predict.profile_sd(3600.0, 3600.0, GAMMA, 0.01) == 0.0
    near = predict.profile_sd(2400.0, 3600.0, GAMMA, 0.01)
    far = predict.profile_sd(1100.0, 3600.0, GAMMA, 0.01)
    assert 0 < near < far


def marathon_of(weekly_km: float, long_run: float, **fields) -> predict.MarathonEstimate:
    day_level = predict.DayLevel(0, float(np.log(SPEED)), 0.02, sd_slow=0.03, **fields)
    return predict.marathon(day_level, predict.LevelHistory(GAMMA, True, gamma_sd=0.01), weekly_km, long_run)


def test_marathon_with_the_training_for_it_is_the_athlete_s_own_curve():
    estimate = marathon_of(60.0, 1.0)
    assert estimate.seconds == pytest.approx(predict.race_time(float(np.log(SPEED)), 42195.0, GAMMA))
    assert estimate.low < estimate.seconds < estimate.high
    assert estimate.high / estimate.seconds > estimate.seconds / estimate.low
    assert estimate.readiness == 1.0 and estimate.cost == 0.0


def test_marathon_without_the_training_is_slower_and_less_sure_never_faster_than_the_curve():
    ready, unready = marathon_of(60.0, 1.0), marathon_of(60.0, 0.0)
    assert unready.seconds == pytest.approx(ready.seconds * np.exp(predict.UNREADY_COST))
    assert unready.high / unready.seconds > ready.high / ready.seconds
    assert unready.seconds / unready.low > ready.seconds / ready.low
    assert marathon_of(10.0, 1.0).seconds == pytest.approx(unready.seconds)
    half = predict.race_time(float(np.log(SPEED)), 21097.5, GAMMA)
    assert all(marathon_of(km, share).seconds > 2 * half for km in (0.0, 30.0, 150.0) for share in (0.0, 0.5, 1.0))


def test_marathon_range_opens_little_by_little_as_the_long_runs_get_old():
    """One run growing a day older must not move the range all at once."""
    estimates = [marathon_of(50.0, predict.long_run_support([(days, 32.0), (days + 7, 32.0)])) for days in range(120)]
    highs = [e.high for e in estimates]
    assert highs[0] == highs[21] < highs[56] < highs[84] == highs[119]
    assert max(later / earlier for earlier, later in zip(highs, highs[1:], strict=False)) < 1.005


def test_one_long_run_alone_is_not_a_preparation():
    assert predict.long_run_support([(3, 15.0)]) == 0.0
    assert predict.long_run_support([(3, 35.0)]) == pytest.approx(0.5)
    assert predict.long_run_support([(3, 35.0), (10, 30.0), (17, 32.0)]) == 1.0
    assert predict.long_run_support([]) == 0.0


def test_weekly_distance_fades_out_instead_of_dropping_a_run_at_once():
    volumes = [predict.weekly_volume([(days, 42.0)]) for days in range(80)]
    assert volumes[0] == volumes[42] == pytest.approx(42.0 / 8)
    assert volumes[70] == 0.0
    assert max(earlier - later for earlier, later in zip(volumes, volumes[1:], strict=False)) < 0.2


def strap_session(bpm: float, **fields):
    runs = steady_history()
    hard = activity(TODAY - timedelta(days=3), 999, efforts={1200: 4.4}, effort_hr={1200: bpm}, **fields)
    comp = computation([*runs, hard])
    return next(e for e in comp.efforts() if e.activity_id == 999), comp


def test_effort_at_the_expected_heart_rate_is_all_out():
    effort, comp = strap_session(0.0)
    expected = comp.lt2_hr(TODAY)[0] + 5  # 20 minutes all-out sit five beats above the one-hour heart rate
    assert strap_session(expected - 4)[0].maximal == {1200.0}
    assert strap_session(expected - 6)[0].maximal == set()
    assert effort.maximal == set()


def test_wrist_heart_rate_never_proves_an_all_out_effort():
    assert strap_session(185.0)[0].maximal == {1200.0}
    assert strap_session(185.0, hr_source="wrist")[0].maximal == set()


def test_best_effort_comes_with_its_heart_rate():
    t = track(1800, speed=3.0, hr=140.0)
    t.speed[600:1320] = 4.5
    t.hr[600:1320] = 175.0
    t.dist = np.cumsum(t.speed)
    speeds, heart = efforts.best_efforts(t, quality.assess(t, 190.0), t.hr)
    assert speeds[720] == pytest.approx(4.5, rel=0.02)
    assert heart[720] == pytest.approx(175.0, abs=1.0)
    assert set(heart) == set(speeds)


def day_levels(values, evidence_day):
    return [
        predict.DayLevel(day=i, level=v, sd=0.03, sd_slow=0.03, evidence_day=evidence_day) for i, v in enumerate(values)
    ]


def test_level_is_uncertain_without_a_recent_reference_effort():
    assert status.level_verdict(day_levels([1.4] * 200, 20)) == {"code": "uncertain", "weeks": 25}
    assert status.level_verdict(day_levels([1.4] * 200, None)) == {"code": "uncertain", "weeks": None}


def test_level_is_rising_when_the_gain_exceeds_what_it_is_known_to():
    values = [1.4] * 180 + [1.45] * 20
    assert status.level_verdict(day_levels(values, 180))["code"] == "rising"


def test_level_is_stable_since_its_last_move():
    values = [1.4] * 150 + [1.41] * 50
    assert status.level_verdict(day_levels(values, 170)) == {"code": "stable", "weeks": 7}
