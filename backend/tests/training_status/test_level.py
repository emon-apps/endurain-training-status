"""The level and its range: what moves them and what does not."""

from datetime import date, timedelta
from itertools import pairwise

import numpy as np
import pytest

from modules.training_status import efforts, load, predict, quality, status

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


def levels(efforts_, daily: list[float], fast_every: int | None = None) -> list[predict.DayLevel]:
    fast_days = np.zeros(len(daily), dtype=bool)
    if fast_every:
        fast_days[::fast_every] = True
    return predict.run_filter(efforts_, GAMMA, 0, len(daily) - 1, *loads(daily), fast_days=fast_days)


def test_race_time_matches_the_curve_by_hand():
    level = float(np.log(SPEED))
    assert predict.race_time(level, SPEED * 3600, GAMMA) == pytest.approx(3600, abs=0.5)
    # 20 minutes: speed is the one-hour speed times the ratio of the two points of the curve
    ratio = (1 - GAMMA * np.log(1200 / 360)) / (1 - GAMMA * np.log(3600 / 360))
    assert predict.race_time(level, SPEED * ratio * 1200, GAMMA) == pytest.approx(1200, abs=0.5)


def test_level_holds_on_half_the_load_while_a_fast_session_is_kept():
    days = levels([race(200)], [100.0] * 201 + [50.0] * 600, fast_every=7)
    assert days[-1].level == days[200].level


def test_half_the_load_widens_the_slow_side_only():
    reduced = levels([race(200)], [100.0] * 201 + [50.0] * 42)[-1]
    steady = levels([race(200)], [100.0] * 243)[-1]
    assert reduced.sd < steady.sd
    assert reduced.sd_slow > steady.sd_slow == pytest.approx(steady.sd)


def test_training_less_than_at_the_last_race_stops_the_fast_side():
    days = levels([race(200)], [100.0] * 201 + [50.0] * 600, fast_every=7)
    # nothing lost: the athlete is taken to be no better than on race day
    assert days[260].sd == 0
    # once something is lost the fast side reaches back to the level of race day and no further
    days = levels([race(200)], [100.0] * 201 + [50.0] * 600)
    assert days[-1].sd * predict.BAND_Z == pytest.approx(days[200].level - days[-1].level)
    more = levels([race(200)], [100.0] * 201 + [120.0] * 100)[-1]
    assert more.sd > 0.03


def test_long_reduced_load_costs_a_little_and_no_more_than_the_cap():
    days = levels([race(200)], [100.0] * 201 + [50.0] * 600)
    # without a fast session, half the load costs 0.1 % a week once the last two weeks average under 70 %
    assert days[208].level == days[200].level > days[209].level
    assert days[200].level - days[350].level == pytest.approx(0.0203, abs=0.0005)
    assert days[200].level - days[-1].level == pytest.approx(predict.REDUCED_CAP)
    # a fast session kept: a third of the load costs nothing for four weeks of it, then 0.1 % a week
    kept = levels([race(200)], [100.0] * 201 + [30.0] * 600, fast_every=7)
    assert kept[229].level == kept[200].level
    assert kept[200].level - kept[350].level == pytest.approx(0.0156, abs=0.0005)


def test_level_only_falls_after_ten_days_of_rest():
    days = levels([race(200)], [100.0] * 201 + [0.0] * 200, fast_every=7)
    assert days[209].level == days[200].level > days[210].level
    # three weeks off cost close to 3 %, six weeks close to 7 %, and never more than `STOP_MAX`
    assert days[200].level - days[221].level == pytest.approx(0.03, abs=0.004)
    assert days[200].level - days[242].level == pytest.approx(0.067, abs=0.004)
    assert 0.105 < days[200].level - days[-1].level < predict.STOP_MAX


def test_level_comes_back_when_training_resumes_and_never_above_where_it_was():
    days = levels([race(200)], [100.0] * 201 + [0.0] * 30 + [100.0] * 60)
    lowest = min(range(201, 291), key=lambda k: days[k].level)
    assert days[200].level - days[lowest].level > 0.04
    rising = [days[k].level for k in range(lowest, 291)]
    assert rising == sorted(rising)
    assert days[-1].level == pytest.approx(days[200].level, abs=0.001)
    assert max(d.level for d in days[201:]) <= days[200].level + 1e-12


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


def test_race_shorter_than_six_minutes_is_ignored():
    plain = levels([race(200)], [100.0] * 320)[-1]
    short = levels([race(200), race(300, SPEED * 1.3, seconds=359.0)], [100.0] * 320)[-1]
    assert (short.level, short.sd, short.sd_slow) == (plain.level, plain.sd, plain.sd_slow)
    ten_minutes = levels([race(200), race(300, SPEED * 1.3, seconds=600.0)], [100.0] * 320)[-1]
    assert plain.level < ten_minutes.level < predict.implied_level(SPEED * 1.3, 600.0, GAMMA)


def short_test(day: int, share: float, seconds: float = 360.0, **fields) -> predict.Effort:
    """A confirmed race whose implied level is `share` above that of a one-hour race at SPEED."""
    return race(day, SPEED * float(np.exp(share)) * predict.endurance_ratio(seconds, GAMMA), seconds, **fields)


def profile_by_hand(seconds: float, gamma_sd: float) -> float:
    a, b = np.log(seconds / 360.0), np.log(3600.0 / 360.0)
    return float(abs(a / (1 - GAMMA * a) - b / (1 - GAMMA * b)) * gamma_sd)


def rise(efforts_, day: int = 400, gamma_sd: float | None = None) -> float:
    daily = [100.0] * (day + 1)
    if gamma_sd is None:
        days = levels(efforts_, daily)
    else:
        days = predict.run_filter(efforts_, GAMMA, 0, day, *loads(daily), gamma_sd=gamma_sd)
    return days[day].level - days[day - 1].level


def test_short_test_moves_the_level_by_the_kalman_gain():
    daily = [100.0] * 401
    # a steady load: the fast side is not held, its width is the filter's own variance
    assert loads(daily)[0][400] >= loads(daily)[0][200]
    days = levels([race(200), short_test(400, 0.03)], daily)
    before, after = days[399], days[400]
    assert before.level == pytest.approx(np.log(SPEED))
    fast = before.sd**2 + predict.DRIFT**2
    sigma = np.hypot(0.02, profile_by_hand(360.0, predict.GAMMA_PRIOR[1]))
    gain = fast / (fast + sigma**2)
    assert after.level == pytest.approx(before.level + gain * 0.03, abs=1e-12)
    assert 0 < after.level - before.level < 0.03
    assert after.sd < before.sd
    assert after.evidence_day == 200


def test_short_test_soon_after_a_race_moves_the_level_less():
    assert 0 < rise([race(200), race(386), short_test(400, 0.03)]) < rise([race(200), short_test(400, 0.03)])


def test_short_test_below_the_level_lowers_it_less_than_it_would_raise_it():
    daily = [100.0] * 401
    days = levels([race(200), short_test(400, -0.03)], daily)
    before, after = days[399], days[400]
    slow = before.sd_slow**2 + predict.DRIFT**2
    sigma = np.hypot(0.05, profile_by_hand(360.0, predict.GAMMA_PRIOR[1]))
    gain = slow / (slow + sigma**2)
    assert after.level == pytest.approx(before.level - gain * 0.03, abs=1e-12)
    assert 0 < before.level - after.level < rise([race(200), short_test(400, 0.03)])


def test_short_test_weighs_less_without_a_personal_endurance_profile():
    efforts_ = [race(200), short_test(400, 0.03)]
    assert 0 < rise(efforts_) < rise(efforts_, gamma_sd=0.01)


def test_short_test_counts_only_confirmed_and_flat():
    daily = [100.0] * 401
    plain = levels([race(200)], daily)[400]
    speed = short_test(400, 0.03).points[0][1]
    detected = predict.Effort(400, [(360.0, speed)], race=True, confirmed=False)
    hilly = short_test(400, 0.03, flat=False)
    for effort in (detected, hilly):
        moved = levels([race(200), effort], daily)[400]
        assert (moved.level, moved.sd, moved.sd_slow) == (plain.level, plain.sd, plain.sd_slow)


def test_short_test_never_sets_the_starting_level():
    days = levels([race(0), short_test(5, 0.3)], [100.0] * 6)
    assert days[0].level == pytest.approx(np.log(SPEED))


def test_short_test_does_not_become_the_effort_the_level_rests_on():
    days = levels([race(200), short_test(400, 0.03)], [100.0] * 402)
    history = predict.LevelHistory(GAMMA, True, days, gamma_sd=predict.GAMMA_PRIOR[1])
    _, low_before, high_before = predict.race_prediction(days[399], "half", history)
    _, low_after, high_after = predict.race_prediction(days[401], "half", history)
    assert high_after / low_after <= high_before / low_before
    assert days[401].evidence_day == 200
    assert days[401].slow_duration == 3600.0


def test_race_of_twelve_minutes_or_more_still_sets_the_level():
    days = levels([race(200), short_test(400, 0.03, seconds=720.0)], [100.0] * 401)
    assert days[400].level == pytest.approx(np.log(SPEED) + 0.03)
    assert days[400].evidence_day == 400


@pytest.mark.parametrize("test_first", [True, False])
def test_short_test_and_session_on_the_same_day_end_between_their_levels(test_first):
    session_ = session(400, SPEED * float(np.exp(0.05)) * predict.endurance_ratio(1200.0, GAMMA))
    order = [short_test(400, 0.03), session_] if test_first else [session_, short_test(400, 0.03)]
    days = levels([race(200), *order], [100.0] * 401)
    assert np.isfinite(days[400].level)
    assert days[399].level < days[400].level <= np.log(SPEED) + 0.05 + 1e-12


def test_short_test_alone_or_on_the_first_day_gives_a_finite_level():
    alone = levels([short_test(0, 0.03)], [100.0] * 30)
    assert np.isfinite([(d.level, d.sd, d.sd_slow) for d in alone]).all()
    without_load = predict.run_filter([short_test(0, 0.03)], GAMMA, 0, 29)
    assert np.isfinite([(d.level, d.sd, d.sd_slow) for d in without_load]).all()


def test_short_test_moves_the_level_as_it_was_known():
    efforts_ = [race(200), short_test(400, 0.03)]
    chronic, daily = loads([100.0] * 402)
    known = predict.track_level_as_known(efforts_, 0, 401, chronic, daily)
    whole = predict.track_level(efforts_, 0, 401, chronic, daily)
    assert known[400][0].level > known[399][0].level
    assert known[400][0].level == pytest.approx(whole.days[400].level)


def test_hilly_race_below_the_level_bounds_the_slow_side():
    plain = levels([race(200)], [100.0] * 500)[-1]
    hilly = levels([race(200), race(499, SPEED * 0.98, flat=False)], [100.0] * 500)[-1]
    assert (hilly.level, hilly.sd) == (plain.level, plain.sd)
    assert hilly.sd_slow < plain.sd_slow
    assert hilly.sd_slow == pytest.approx(np.hypot(np.log(0.98), 0.03))


def test_hilly_race_near_the_level_stops_the_slow_decline_like_a_session():
    daily = [100.0] * 201 + [50.0] * 200
    plain = levels([race(200)], daily)
    assert plain[300].level < plain[299].level
    speed = float(np.exp(plain[300].level - 0.001))
    hilly = levels([race(200), race(300, speed, flat=False)], daily)
    run = levels([race(200), session(300, speed, seconds=3600.0)], daily)
    assert [d.level for d in hilly] == pytest.approx([d.level for d in run])
    assert [d.sd_slow for d in hilly] == pytest.approx([d.sd_slow for d in run])
    # The load holds the level again: nothing more is lost, and half the load being half the week before the
    # loss, the 1.3 % lost comes back from the next day, a tenth of what is left a day, all of it by day 332.
    assert hilly[301].level > hilly[300].level
    assert hilly[340].level == pytest.approx(hilly[199].level, abs=1e-12)
    assert plain[340].level < plain[300].level


def test_endurance_profile_reads_no_race_shorter_than_six_minutes():
    half = predict.Effort(0, [(5400.0, 21097.5 / 5400.0)], race=True, confirmed=True)
    alone = predict.estimate_gamma([half])
    too_short = predict.Effort(30, [(300.0, 4.7)], race=True, confirmed=True)
    assert predict.estimate_gamma([half, too_short]) == alone
    six_minutes = predict.Effort(30, [(360.0, 4.665)], race=True, confirmed=True)
    assert predict.estimate_gamma([half, six_minutes])[0] != alone[0]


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
    return predict.marathon(day_level, predict.LevelHistory(GAMMA, True, gamma_sd=0.01), weekly_km, long_run, 2)


def test_marathon_with_the_training_for_it_is_the_athlete_s_own_curve():
    estimate = marathon_of(70.0, 1.0)
    assert estimate.seconds == pytest.approx(predict.race_time(float(np.log(SPEED)), 42195.0, GAMMA))
    assert estimate.low < estimate.seconds < estimate.high
    assert estimate.high / estimate.seconds > estimate.seconds / estimate.low
    assert estimate.readiness == 1.0 and estimate.cost == 0.0


def test_marathon_without_the_training_is_slower_and_less_sure_never_faster_than_the_curve():
    ready, unready = marathon_of(70.0, 1.0), marathon_of(10.0, 0.0)
    assert unready.seconds == pytest.approx(ready.seconds * np.exp(0.08))
    assert unready.high / unready.seconds > ready.high / ready.seconds
    assert unready.seconds / unready.low > ready.seconds / ready.low
    # Volume and long runs add up: neither one alone makes the whole preparation, nor its whole lack.
    assert marathon_of(10.0, 1.0).cost == pytest.approx(0.04)
    assert marathon_of(70.0, 0.0).cost == pytest.approx(0.04)
    half = predict.race_time(float(np.log(SPEED)), 21097.5, GAMMA)
    assert all(marathon_of(km, share).seconds > 2 * half for km in (0.0, 30.0, 150.0) for share in (0.0, 0.5, 1.0))


def test_marathon_range_opens_little_by_little_as_the_long_runs_get_old():
    """One run growing a day older must not move the range all at once."""
    estimates = [marathon_of(50.0, predict.long_run_support([(days, 32.0), (days + 7, 32.0)])) for days in range(120)]
    highs = [e.high for e in estimates]
    assert highs[0] == highs[21] < highs[56] < highs[84] == highs[119]
    assert max(later / earlier for earlier, later in pairwise(highs)) < 1.005


def test_one_long_run_alone_is_not_a_preparation():
    assert predict.long_run_support([(3, 15.0)]) == 0.0
    assert predict.long_run_support([(3, 35.0)]) == pytest.approx(0.5)
    assert predict.long_run_support([(3, 35.0), (10, 30.0), (17, 32.0)]) == 1.0
    assert predict.long_run_support([]) == 0.0


def test_weekly_distance_fades_out_instead_of_dropping_a_run_at_once():
    volumes = [predict.weekly_volume([(days, 42.0)]) for days in range(80)]
    assert volumes[0] == volumes[42] == pytest.approx(42.0 / 8)
    assert volumes[70] == 0.0
    assert max(earlier - later for earlier, later in pairwise(volumes)) < 0.2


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


# A personal endurance profile that keeps its speed over long durations: what the plan reads each week.
WEEK = date(2026, 11, 30).toordinal()  # a Monday


def profile(gamma: float = 0.05, sd: float = 0.015, personal: bool = True, since: int | None = 10):
    return predict.LevelHistory(gamma, personal, [], sd, None if since is None else WEEK - since)


def test_a_recent_clear_personal_profile_keeps_its_speed_over_long_durations():
    assert predict.long_end_strong(profile(), WEEK) is True


@pytest.mark.parametrize(
    "fields",
    [
        {"personal": False},
        {"since": None},
        {"since": 401},
        {"gamma": 0.054, "sd": 0.01},  # the 3 h to 20 min ratio is 4.9 % over that of the population value
        {"sd": 0.021},  # one standard deviation reaches past the population value
    ],
)
def test_each_condition_alone_keeps_the_profile_from_counting(fields):
    assert predict.long_end_strong(profile(**fields), WEEK) is False


@pytest.mark.parametrize("fields", [{"since": 400}, {"gamma": 0.053, "sd": 0.01}, {"sd": 0.019}])
def test_the_profile_counts_on_the_near_side_of_each_bound(fields):
    assert predict.long_end_strong(profile(**fields), WEEK) is True


def test_the_profile_is_as_fresh_on_thursday_as_it_was_on_monday():
    history = profile(since=399)
    thursday = WEEK + 3  # 402 days after the race
    assert predict.long_end_strong(history, WEEK) is True
    assert predict.long_end_strong(history, thursday) is True
    assert predict.long_end_strong(profile(since=401), WEEK + 6) is False


def profile_races() -> list[predict.Effort]:
    """A 20-minute race and a 90-minute one 200 days apart on a curve of 0.05, then one too late to pair."""

    def on_curve(day: int, seconds: float) -> predict.Effort:
        return race(day, SPEED * predict.endurance_ratio(seconds, 0.05), seconds)

    return [on_curve(100, 1200.0), on_curve(300, 5400.0), on_curve(1000, 3600.0), race(320, flat=False)]


def test_the_profile_values_stay_those_of_its_pairs():
    a, b = np.log(1200.0 / 360.0), np.log(5400.0 / 360.0)
    pair_sd = np.hypot(predict.GAMMA_PAIR_NOISE, predict.DRIFT * np.sqrt(200)) / (b - a)
    mean, sd = predict.GAMMA_PRIOR
    weights = 1 / sd**2 + 1 / pair_sd**2
    gamma, personal, gamma_sd, _ = predict.estimate_gamma(profile_races())
    assert gamma == pytest.approx((mean / sd**2 + 0.05 / pair_sd**2) / weights)
    assert personal is True
    assert gamma_sd == pytest.approx(1 / np.sqrt(weights))
    alone = predict.estimate_gamma([race(100)])
    assert alone[:2] == (pytest.approx(mean), False)
    assert alone[2:] == (pytest.approx(sd), None)


def test_the_day_of_the_latest_paired_race_is_kept_and_kept_as_it_was_known():
    efforts_ = profile_races()
    assert predict.track_level(efforts_, 0, 1001).last_pair_day == 300
    known = predict.track_level_as_known(efforts_, 0, 1001)
    assert known[299][1].last_pair_day is None
    assert {view.last_pair_day for _, view in known[300:]} == {300}
