"""Without a race, a test, an all-out effort or a level given, the level is projected from the runs and their pulse."""

import dataclasses
import json
import math
import statistics
from datetime import date, timedelta

import numpy as np
import pytest

from modules.training_status import predict, service, status

from . import frozen, histories
from .histories import END, HOUR_SPEED, RACE_SECONDS
from .test_declared_level import ten_k

GAMMA = predict.GAMMA_PRIOR[0]
JOG_SPEED = 3.2  # m/s, the speed of `histories.jogs_read`
JOG_TEN_K = 10000 / JOG_SPEED  # 52:05, ten kilometres at the pace of the easy runs
# What the pulse of 140 lacks to be that of 45 minutes all-out, for a maximum of 185 and a resting heart rate of 48.
EASY_GAP = 0.213


def shown(activities, hr_max: float = 185.0, source: str = "profile", day: date = END, **options) -> dict:
    body, _, _ = service.compute_status(
        histories.until(activities, day), histories.health(day), hr_max, source, "male", day, **options
    )
    return json.loads(json.dumps(body, default=str))


def last_level(activities, hr_max: float = 185.0, source: str = "profile") -> predict.DayLevel:
    comp = status.StatusComputation(list(activities), histories.health(END), hr_max, "male", END, hr_max_source=source)
    comp.compute_loads()
    series = comp.daily_series()
    return predict.track_level(
        comp.efforts(), comp.first_day.toordinal(), END.toordinal(), series["long"], series["daily"]
    ).days[-1]


def ten(body: dict) -> dict:
    return body["predictions"]["races"]["10k"]


def width(race: dict) -> float:
    return race["high"] / race["low"]


def without_pulse() -> list:
    return [dataclasses.replace(a, effort_hr={}) for a in histories.jogs_read()]


def jog(day: int, gap: float | None = EASY_GAP, speed: float = JOG_SPEED, seconds: float = 2700.0) -> predict.Effort:
    """A training effort as `status.efforts` gives it for an easy run, its pulse `gap` under an all-out one."""
    return predict.Effort(day, [(seconds, speed)], gap={} if gap is None else {seconds: gap}, run_speed=speed)


def at_level(level: float, seconds: float = 1200.0) -> float:
    """Speed held over `seconds` by an athlete at this level."""
    return float(np.exp(level)) * predict.endurance_ratio(seconds, GAMMA)


def filter_alone(efforts: list[predict.Effort]) -> list[predict.Effort]:
    """The same efforts with nothing to project from: what the filter holds."""
    return [dataclasses.replace(e, gap={}, run_speed=None) for e in efforts]


def jogs() -> list[predict.Effort]:
    """Ten easy runs every other day from day 0."""
    return [jog(2 * k) for k in range(10)]


JOG_LEVEL = predict.implied_level(JOG_SPEED, 2700.0, GAMMA)


# ---- what is shown --------------------------------------------------------------------------------------------------


ORDERED = [
    pytest.param(histories.jogs_read, 185.0, "profile", id="easy-runs"),
    pytest.param(lambda: histories.jogs_read(hr_source="optical"), 185.0, "profile", id="easy-runs-wrist"),
    pytest.param(histories.jogs_read, 185.0, "age", id="easy-runs-age"),
    pytest.param(histories.jogs_read, 185.0, "default", id="easy-runs-default"),
    pytest.param(without_pulse, 185.0, "profile", id="easy-runs-no-pulse"),
    pytest.param(histories.newcomer, 190.0, "profile", id="newcomer"),
    pytest.param(lambda: histories.constant(race_days_ago=100), 190.0, "profile", id="steady"),
]


@pytest.mark.parametrize(("activities", "hr_max", "source"), ORDERED)
def test_easy_is_slower_than_threshold_which_is_slower_than_vo2max(activities, hr_max, source):
    paces = shown(activities(), hr_max, source)["suggestion"]["paces"]

    assert paces["easy"] > paces["threshold"] > paces["vo2max_slow"] >= paces["vo2max_fast"], paces
    assert paces["endurance_slow"] >= paces["endurance_fast"] > paces["threshold"], paces


@pytest.fixture(scope="module")
def easy_runs():
    return shown(histories.jogs_read())


def test_easy_runs_alone_project_a_level_above_their_own_pace(easy_runs):
    race = ten(easy_runs)

    assert race["seconds"] < JOG_TEN_K, f"10 km in {race['seconds']:.0f} s, slower than the easy runs' pace"
    assert race["low"] < 0.96 * race["seconds"], f"fast side {race['low'] / race['seconds'] - 1:+.1%}"
    assert race["high"] > 1.04 * race["seconds"], f"slow side {race['high'] / race['seconds'] - 1:+.1%}"
    assert easy_runs["fitness"]["verdict"]["code"] == "uncertain"
    day = last_level(histories.jogs_read())
    assert day.projected and not day.anchored and not day.generic


def test_runs_near_an_all_out_pulse_keep_the_slow_side_on_what_was_run():
    race = ten(shown(histories.jogs_read(bpm=160)))
    run = predict.race_time(JOG_LEVEL, 10000.0, GAMMA)

    assert race["seconds"] < run
    assert race["high"] <= run, f"slow side {race['high']:.0f} s, what was run {run:.0f} s"


@pytest.mark.parametrize(
    ("activities", "source"),
    [pytest.param(histories.jogs_read, "default", id="default-hr-max"), pytest.param(without_pulse, "profile")],
)
def test_without_a_pulse_to_read_the_level_is_the_usual_ratio_of_easy_running(activities, source, easy_runs):
    body = shown(activities(), source=source)

    assert body["fitness"]["thresholds"]["60"]["pace"] == pytest.approx(1000 * predict.EASY_SHARE / JOG_SPEED)
    assert width(ten(body)) > width(ten(easy_runs))


def test_a_maximum_heart_rate_from_age_widens_the_range(easy_runs):
    assert width(ten(shown(histories.jogs_read(), source="age"))) > width(ten(easy_runs))


def test_the_wrist_pulse_places_a_run_but_never_proves_it_all_out():
    def last_effort(source: str = "profile", bpm: float = 140.0, hr_source: str = "strap") -> predict.Effort:
        # the best stretches at `bpm`, the run as a whole easy: a run hard throughout would be a detected race
        runs = [dataclasses.replace(a, effort_hr=dict.fromkeys(a.efforts, bpm)) for a in histories.jogs_read()]
        runs = [dataclasses.replace(a, hr_source=hr_source) for a in runs]
        comp = status.StatusComputation(runs, histories.health(END), 185.0, "male", END, hr_max_source=source)
        comp.compute_loads()
        return comp.efforts()[-1]

    wrist = last_effort(bpm=175.0, hr_source="optical")
    assert wrist.maximal == set()
    assert wrist.gap == dict.fromkeys((720.0, 1200.0, 1800.0, 2700.0), 0.0)
    assert last_effort("default", 175.0, "optical").gap == {}
    assert last_effort(bpm=175.0).maximal == {720.0, 1200.0, 1800.0, 2700.0}
    easy = last_effort()
    assert easy.gap[2700.0] == pytest.approx(EASY_GAP, abs=0.001)
    assert easy.run_speed == pytest.approx(JOG_SPEED)


# ---- the projection and the filter --------------------------------------------------------------------------------


def test_runs_at_an_all_out_pulse_raise_nothing():
    days = predict.run_filter([jog(2 * k, gap=0.0) for k in range(10)], GAMMA, 0, 30)
    alone = predict.run_filter(filter_alone([jog(2 * k, gap=0.0) for k in range(10)]), GAMMA, 0, 30)

    assert [d.level for d in days] == [d.level for d in alone]
    assert not any(d.projected for d in days)


def test_two_sessions_at_an_all_out_pulse_bring_ten_easy_runs_down():
    high = predict.run_filter(jogs(), GAMMA, 0, 19)[-1].level
    below = high - 0.10  # slower than the threshold pace projected
    sessions = [jog(day, gap=0.0, speed=at_level(below), seconds=1200.0) for day in (20, 22)]
    day = predict.run_filter([*jogs(), *sessions], GAMMA, 0, 23)[-1]

    assert day.level <= high - 0.05, f"{day.level - high:+.3f} from {high:.3f}, sessions at {below:.3f}"
    assert day.level >= below


@pytest.mark.parametrize(
    ("anchor", "declared"),
    [
        pytest.param(predict.Effort(20, [(2400.0, 3.6)], race=True, confirmed=True), (), id="confirmed-race"),
        pytest.param(predict.Effort(20, [(2400.0, 3.6)], race=True), (), id="detected-race"),
        pytest.param(predict.Effort(20, [(2400.0, 2.8)], race=True), (), id="detected-race-below"),
        pytest.param(None, (predict.Declaration(20, 3600.0, 3.4, 0.03),), id="level-given"),
        pytest.param(predict.Effort(20, [(1200.0, 4.0)], maximal={1200.0}), (), id="all-out"),
        pytest.param(predict.Effort(20, [(2700.0, JOG_SPEED)], maximal={2700.0}), (), id="all-out-at-the-level"),
    ],
)
def test_from_the_day_the_level_is_anchored_it_is_the_filter_s(anchor, declared):
    efforts = [*jogs(), *([anchor] if anchor else []), jog(24), jog(26)]
    days = predict.run_filter(efforts, GAMMA, 0, 40, declared=declared)
    base = predict.run_filter(filter_alone(efforts), GAMMA, 0, 40, declared=declared)

    assert days[19].projected
    after = [(d.level, d.sd, d.sd_slow, d.projected) for d in days[20:]]
    assert after == [(d.level, d.sd, d.sd_slow, False) for d in base[20:]]
    assert all(d.anchored for d in days[20:]) and not any(d.anchored for d in days[:20])


def test_a_session_above_the_filter_proves_no_anchor():
    session = predict.Effort(20, [(1200.0, at_level(JOG_LEVEL + 0.05))], gap={1200.0: 0.05}, run_speed=3.4)
    day = predict.run_filter([*jogs(), session], GAMMA, 0, 21)[-1]

    assert day.evidence_day == 20, "the session sets the level the filter holds"
    assert day.projected and not day.anchored


def test_more_easy_runs_do_not_narrow_the_range():
    spreads = [predict.run_filter([jog(2 * k) for k in range(n)], GAMMA, 0, 40)[-1] for n in (1, 10, 20)]

    assert all(d.projected for d in spreads)
    assert [d.sd for d in spreads] == pytest.approx([spreads[0].sd] * 3, rel=1e-12)


def test_the_slow_side_widens_with_the_projection():
    day = predict.run_filter(jogs(), GAMMA, 0, 19)[-1]

    assert day.sd_slow == pytest.approx(day.sd), "the projection lies far above what was run"
    near = predict.run_filter([jog(2 * k, gap=0.01) for k in range(10)], GAMMA, 0, 19)[-1]
    assert near.projected
    assert near.sd_slow == pytest.approx(predict.SIGMA_EFFORT), "close to what was run, an effort's own spread"


def test_a_run_without_pulse_among_runs_with_one_does_not_weigh():
    alone = predict.run_filter(jogs(), GAMMA, 0, 30)[-1].level
    mixed = [*jogs()[:5], jog(9, gap=None, speed=4.0), *jogs()[5:]]
    assert predict.run_filter(mixed, GAMMA, 0, 30)[-1].level == pytest.approx(alone)


def test_a_wrist_sensor_that_drops_out_on_one_run_barely_moves_the_projection():
    alone = predict.run_filter(jogs(), GAMMA, 0, 30)[-1].level
    dropped = [*jogs()[:9], jog(18, gap=0.7)]
    assert abs(predict.run_filter(dropped, GAMMA, 0, 30)[-1].level - alone) < 0.01


def test_after_two_months_off_the_projection_reads_the_last_ten_runs():
    back = [jog(80 + 2 * k, gap=0.1) for k in range(3)]
    days = predict.run_filter([*jogs(), *back], GAMMA, 0, 84)

    assert days[79].level == days[18].level, "a day without a run moves nothing"
    assert days[84].level == pytest.approx(predict.project_level([*jogs()[3:], *back], GAMMA)[0])
    assert days[84].level < days[79].level


def test_two_athletes_one_after_the_other_share_nothing():
    first = predict.run_filter(jogs(), GAMMA, 0, 30)
    predict.run_filter([jog(2 * k, gap=0.05) for k in range(10)], GAMMA, 0, 30)
    assert [d.level for d in predict.run_filter(jogs(), GAMMA, 0, 30)] == [d.level for d in first]


def test_a_level_given_ends_the_projection_from_its_day():
    activities = histories.jogs_read()
    said = END - timedelta(days=20)
    body = shown(activities, declared=ten_k(said))

    assert ten(body)["seconds"] > RACE_SECONDS
    # mixed with what the filter holds, never with the projection, which is some 10 % faster
    assert 1000 / HOUR_SPEED < body["fitness"]["thresholds"]["60"]["pace"] < 1000 / HOUR_SPEED * 1.05


# ---- the real history ---------------------------------------------------------------------------------------------


def frozen_computation(activities, inputs) -> status.StatusComputation:
    comp = status.StatusComputation(
        list(activities),
        list(inputs["health"]),
        inputs["hr_max"],
        inputs["sex"],
        inputs["today"],
        easy_hr=inputs["easy_hr"],
        hr_max_source=inputs["hr_max_source"],
    )
    comp.compute_loads()
    return comp


def on_the_wrist(a: status.Activity, **fields) -> status.Activity:
    """The run as recorded with a wrist sensor and never marked a race."""
    source = "optical" if a.hr_source == "strap" else a.hr_source
    return dataclasses.replace(a, hr_source=source, is_race=None, **fields)


@frozen.needs_fixtures
def test_the_real_history_replayed_without_races_projects_the_level_of_its_races():
    """The athlete as one who never races and wears the pulse on the wrist, at the eve of each of their races."""
    inputs = frozen.load_status_inputs()
    real = frozen_computation(inputs["activities"], inputs)
    efforts = real.efforts()
    gamma = predict.estimate_gamma(efforts)[0]
    races = sorted((e for e in efforts if e.race and e.confirmed and e.flat and e.best(gamma)), key=lambda e: e.day)
    wrist = frozen_computation(
        [on_the_wrist(a, blocks=[]) for a in real.activities if not (a.sport == "running" and a.race)], inputs
    )

    def easy(a: status.Activity) -> bool:
        athlete = wrist.athlete(a.day)
        bpm = status.mean_hr(a.hr_seconds)
        return bpm is not None and bpm <= athlete.hr_rest + 0.72 * (athlete.hr_max - athlete.hr_rest)

    # A hard run of someone who never races is detected as one, which places the level: left out here.
    sessions = [a for a in wrist.activities if not (a.sport == "running" and a.race)]
    jogs = [a for a in sessions if a.sport != "running" or (not a.hard and easy(a))]
    figures = {"detected races left out": len(wrist.activities) - len(sessions), "races": len(races)}
    for name, activities in (("easy runs", jogs), ("with sessions", sessions)):
        comp = frozen_computation(activities, inputs)
        account = comp.efforts()
        first = comp.first_day.toordinal()
        errors, anchored = [], 0
        for race in races:
            eve = predict.run_filter([e for e in account if e.day < race.day], GAMMA, first, race.day - 1)[-1]
            errors.append(math.exp(eve.level - race.best(gamma)[0]) - 1)
            anchored += eve.anchored
        figures[name] = [f"{e:+.1%}" for e in errors]
        figures[f"{name} mean"] = f"{statistics.mean(errors):+.1%}"
        assert anchored == 0, f"{name}: anchored at {anchored} eves"
        assert -0.05 <= statistics.mean(errors) <= 0.05, figures
        assert max(abs(e) for e in errors) <= 0.20, figures

    detected = frozen_computation([on_the_wrist(a) for a in real.activities], inputs)
    account = detected.efforts()
    first = detected.first_day.toordinal()
    for race in races:
        before = [e for e in account if e.day < race.day]
        eve = predict.run_filter(before, GAMMA, first, race.day - 1)[-1]
        alone = predict.run_filter(filter_alone(before), GAMMA, first, race.day - 1)[-1]
        assert eve.anchored and not eve.projected, date.fromordinal(race.day)
        assert eve.level == alone.level


@frozen.needs_fixtures
def test_the_real_account_changes_only_before_its_first_anchored_day():
    """Its frozen status may differ only in the points drawn before the first day a level was anchored."""
    inputs = frozen.load_status_inputs()
    body, _, context = service.compute_status(
        inputs["activities"],
        inputs["health"],
        inputs["hr_max"],
        inputs["hr_max_source"],
        inputs["sex"],
        inputs["today"],
        inputs["easy_hr"],
    )
    comp = frozen_computation(inputs["activities"], inputs)
    series = comp.daily_series()
    days = predict.track_level(
        comp.efforts(), comp.first_day.toordinal(), inputs["today"].toordinal(), series["long"], series["daily"]
    ).days
    anchor = next(d.day for d in days if d.anchored)
    since = date.fromordinal(anchor).isoformat()
    expected = json.loads((frozen.FOLDER / "status_expected.json").read_text())
    found = frozen.differences(expected, frozen.as_json({**body, "context": context}))

    outside = []
    for line in found:
        path = line.split(": ")[0].split("/")[1:]
        drawn = path[:2] in (["predictions", "history"], ["fitness", "threshold_history"])
        if drawn and len(path) > 2 and path[2].isdigit() and expected[path[0]][path[1]][int(path[2])]["day"] < since:
            continue
        outside.append(line)
    assert not outside, f"first anchored day {since}, {len(outside)} other differences:\n" + "\n".join(outside[:40])
