"""The endurance pace written on every easy and long run: measured, read off the pulse, usual, or from the level."""

import dataclasses
import json
import math
import statistics
from datetime import date, timedelta

import pytest

from modules.training_status import predict, service, status

from . import frozen, histories
from .helpers import activity, nights
from .histories import END
from .test_declared_level import ten_k
from .test_easy_pace import FIRST_SLOPE, daily, slope_runs
from .test_projected_level import frozen_computation

JOG_PACE = 1000 / 3.2  # the pace of `histories.jogs_read`
READ = dict.fromkeys((720, 1200, 1800, 2700), 3.0)


def paces(activities, day: date = END, hr_max: float = 185.0, source: str = "profile", health=None, **options):
    health = histories.health(day) if health is None else health
    body, _, _ = service.compute_status(
        histories.until(activities, day), health, hr_max, source, "male", day, **options
    )
    return json.loads(json.dumps(body, default=str))


def rest_50(day: date = END) -> list[status.HealthDay]:
    """Nights whose resting heart rate is 50: with a maximum of 185, 150 bpm is 74 % of the reserve, 130 is 59 %."""
    return nights(120, today=day, resting=50.0)


def endurance(body: dict) -> tuple[float | None, float | None]:
    p = body["suggestion"]["paces"]
    return p["endurance_slow"], p["endurance_fast"]


# ---- the order of the sources, executed ---------------------------------------------------------------------------


def test_a_measured_pace_comes_before_the_pulse_the_usual_pace_and_the_level():
    slow, fast = status.endurance_range(math.log(4.0), 3.0, 2.5, 400.0)

    assert slow == pytest.approx(1000 / 3.0)
    assert fast / slow == pytest.approx(0.866, abs=0.001), "59 to 66 % of the reserve"


def test_without_a_measured_pace_the_pulse_comes_before_the_usual_pace():
    slow, fast = status.endurance_range(math.log(4.0), None, 2.5, 400.0)

    assert slow == pytest.approx(1000 / 2.5)
    assert fast < slow


def test_without_a_pulse_the_usual_pace_is_one_figure_never_slowed():
    assert status.endurance_range(math.log(4.0), None, None, 400.0) == (400.0, 400.0)


def test_without_a_run_the_level_gives_the_range():
    slow, fast = status.endurance_range(math.log(4.0), None, None, None)

    assert 1000 / 4.0 < fast < slow
    assert slow == pytest.approx(1000 / (4.0 * (1 - predict.PULSE_SLOPE * (status.LT2_DEFAULT - 0.59))))


def test_an_unknown_level_gives_no_pace_whatever_else_there_is():
    assert status.endurance_range(None, 3.0, 2.5, 400.0) is None
    assert status.endurance_range(None, None, None, 400.0) is None


# ---- source 1: the pace the Fitness page measures -----------------------------------------------------------------


STRAPPED_LAST = FIRST_SLOPE + timedelta(days=9)


def shown_on(runs: list[status.Activity], today: date) -> dict:
    body, _, _ = service.compute_status(runs, [], 190.0, "profile", "male", today)
    return json.loads(json.dumps(body, default=str))


def strapped(days_after: int, wrist: tuple[status.Activity, ...] = ()) -> tuple[dict, date]:
    """Easy-pace blocks with a chest strap, efforts read so that the level is known, shown `days_after` the last."""
    runs = [*slope_runs(), *daily(FIRST_SLOPE, 10)]
    runs = [dataclasses.replace(a, efforts=READ, effort_hr=dict.fromkeys(READ, 140.0)) for a in runs]
    today = STRAPPED_LAST + timedelta(days=days_after)
    return shown_on([*runs, *wrist], today), today


def wrist_runs(first: date, speed: float = 3.3) -> tuple[status.Activity, ...]:
    """Ten easy runs every other day from `first`, with a wrist sensor and no block the strap index could read."""
    return tuple(
        activity(
            first + timedelta(days=2 * k),
            5000 + k,
            hr_source="optical",
            distance=50 * 60 * speed,
            efforts=dict.fromkeys(READ, speed),
            effort_hr=dict.fromkeys(READ, 140.0),
        )
        for k in range(10)
    )


def test_with_an_easy_pace_measured_today_the_range_starts_at_it():
    body, today = strapped(5)
    point = body["fitness"]["index"][-1]
    assert point["day"] == today.isoformat()
    assert body["predictions"]["level_known"] is True

    slow, fast = endurance(body)
    assert slow == pytest.approx(point["pace"])
    assert fast / slow == pytest.approx(0.866, abs=0.001)


def test_an_easy_pace_ended_91_days_ago_gives_way_to_the_recent_runs_read_at_their_pulse():
    recent = wrist_runs(STRAPPED_LAST + timedelta(days=80))
    ended, today = strapped(100, recent)
    assert ended["fitness"]["index_ended"] is True

    slow, _ = endurance(ended)
    alone = endurance(shown_on(list(recent), today))
    assert slow == alone[0], "the strap runs, 100 days old and more, are not read"
    # 140 bpm is 64 % of the reserve: read back to 59 %, slower than the 3.3 m/s run
    assert slow > 1000 / 3.3 * 1.05


# ---- source 2: the runs read back to the easy pulse ---------------------------------------------------------------


def test_runs_at_a_high_pulse_give_a_slower_endurance_pace_than_their_own():
    slow, fast = endurance(paces(histories.jogs_read(bpm=150, hr_source="optical"), health=rest_50()))

    assert slow > JOG_PACE * 1.1, f"{slow:.0f} s/km against the runs' {JOG_PACE:.0f}"
    assert fast < slow


def test_runs_at_the_easy_pulse_give_their_own_pace():
    slow, _ = endurance(paces(histories.jogs_read(bpm=130, hr_source="optical"), health=rest_50()))

    assert slow == pytest.approx(JOG_PACE, rel=0.02)


def test_two_runs_with_a_pulse_are_not_enough_and_give_the_usual_pace():
    runs = histories.jogs_read(bpm=130)
    runs = [dataclasses.replace(a, hr_seconds={}) for a in runs[:-2]] + runs[-2:]
    body = paces(runs, health=rest_50())

    assert endurance(body) == (body["suggestion"]["paces"]["easy"],) * 2
    assert body["suggestion"]["paces"]["easy"] == pytest.approx(JOG_PACE)


def test_a_maximum_heart_rate_from_age_reads_the_pulse():
    slow, _ = endurance(paces(histories.jogs_read(bpm=150, hr_source="optical"), source="age", health=rest_50()))

    assert slow > JOG_PACE * 1.1


@pytest.mark.parametrize("back", [False, True], ids=["nothing-since", "runs-without-pulse-since"])
def test_runs_older_than_91_days_are_not_read_at_their_pulse(back):
    """Runs at a high pulse, then a stop of 150 days; with runs since, these carry no pulse to read."""
    before = histories.jogs_read(bpm=150, hr_source="optical")
    day = END + timedelta(days=150)
    since = [
        dataclasses.replace(a, activity_id=1000 + a.activity_id, day=a.day + timedelta(days=150), hr_seconds={})
        for a in before[-5:]
    ]
    body = paces([*before, *(since if back else [])], day=day, health=rest_50(day))
    assert body["predictions"]["level_known"] is True
    p = body["suggestion"]["paces"]

    if back:
        assert p["easy"] == pytest.approx(JOG_PACE)
        assert endurance(body) == (p["easy"], p["easy"])
    else:
        share = 1 - predict.PULSE_SLOPE * (status.LT2_DEFAULT - status.INDEX_FRACTION)
        assert endurance(body)[0] == pytest.approx(p["threshold"] / share, rel=1e-6)


# ---- source 3: the usual pace, never slowed without a pulse to read -------------------------------------------------


def without_pulse() -> list[status.Activity]:
    return [dataclasses.replace(a, hr_seconds={}, effort_hr={}) for a in histories.jogs_read()]


@pytest.mark.parametrize(
    ("activities", "source"),
    [
        pytest.param(histories.jogs_read, "default", id="default-hr-max"),
        pytest.param(without_pulse, "profile", id="no-pulse"),
    ],
)
def test_without_a_pulse_to_read_the_range_is_the_usual_pace(activities, source):
    body = paces(activities(), source=source)
    assert body["predictions"]["level_known"] is True

    assert endurance(body) == (body["suggestion"]["paces"]["easy"],) * 2
    assert body["suggestion"]["paces"]["easy"] == pytest.approx(JOG_PACE)


def test_easy_runs_of_different_paces_over_eight_weeks_give_their_median_as_the_range():
    first = END - timedelta(days=59)
    speeds = (2.9, 3.1, 3.3, 3.5)
    runs = [
        activity(
            first + timedelta(days=3 * k),
            1 + k,
            distance=50 * 60 * speeds[k % 4],
            hr_seconds={},
            efforts=dict.fromkeys(READ, speeds[k % 4]),
            effort_hr=dict.fromkeys(READ, 140.0),
        )
        for k in range(20)
    ]
    assert min(a.day for a in runs) < END - timedelta(days=14)
    body = paces(runs)
    assert body["predictions"]["level_known"] is True
    p = body["suggestion"]["paces"]

    read = [1000 / speeds[k % 4] for k, a in enumerate(runs) if (END - a.day).days <= 56]
    assert p["easy"] == pytest.approx(statistics.median(read))
    assert endurance(body) == (p["easy"], p["easy"])


# ---- source 4: a declared level without a run ---------------------------------------------------------------------


def test_a_cyclist_s_declared_level_gives_a_range_slower_than_the_threshold():
    rides = [a for a in histories.cyclist() if a.sport != "running"]
    body = paces(rides, hr_max=190.0, declared=ten_k(END - timedelta(days=60), 2700))
    assert body["predictions"]["level_known"] is True
    threshold = body["suggestion"]["paces"]["threshold"]

    slow, fast = endurance(body)
    assert threshold < fast < slow
    share = 1 - predict.PULSE_SLOPE * (status.LT2_DEFAULT - status.INDEX_FRACTION)
    assert slow == pytest.approx(threshold / share, rel=0.01)


# ---- nothing: a level not known ---------------------------------------------------------------------------------


def unsure_easy_runs() -> list[status.Activity]:
    """Fifty minutes of easy running every other day with a pulse, its speed too unsure for a level to be read."""
    first = END - timedelta(days=59)
    return [
        dataclasses.replace(
            histories.easy_run(first + timedelta(days=k), 1 + k),
            speed_score=0.7,
            efforts=dict.fromkeys((720, 1200, 1800, 2700), 3.2),
            effort_hr=dict.fromkeys((720, 1200, 1800, 2700), 140.0),
        )
        for k in range(0, 60, 2)
    ]


@pytest.mark.parametrize(
    "activities", [pytest.param(histories.treadmill, id="no-distance"), pytest.param(unsure_easy_runs, id="unsure")]
)
def test_a_level_not_known_gives_no_endurance_pace(activities):
    body = paces(activities(), hr_max=190.0)
    assert body["predictions"]["level_known"] is False

    assert endurance(body) == (None, None)


def test_the_unsure_runs_would_give_a_usual_pace():
    """What the unknown level holds back: the easy runs of `unsure_easy_runs` are read for the usual pace."""
    assert paces(unsure_easy_runs(), hr_max=190.0)["suggestion"]["paces"]["easy"] == pytest.approx(JOG_PACE)


# ---- a day without a run moves nothing ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("activities", "source"),
    [
        pytest.param(lambda: histories.jogs_read(bpm=150, hr_source="optical"), "profile", id="pulse"),
        pytest.param(histories.jogs_read, "default", id="usual"),
    ],
)
def test_a_day_without_a_run_leaves_the_range_where_it_was(activities, source):
    runs = activities()
    assert END not in {a.day for a in runs}
    day = END + timedelta(days=1)

    before = endurance(paces(runs, source=source, health=rest_50()))
    after = endurance(paces(runs, day=day, source=source, health=rest_50(day)))
    assert before[0] is not None
    assert after == before


# ---- the real history ---------------------------------------------------------------------------------------------


@frozen.needs_fixtures
def test_the_real_runs_read_at_their_pulse_give_the_measured_easy_pace():
    """At the eve of each race, the pace read off the pulse of the last runs against the one the strap measured."""
    inputs = frozen.load_status_inputs()
    real = frozen_computation(inputs["activities"], inputs)
    efforts = real.efforts()
    gamma = predict.estimate_gamma(efforts)[0]
    races = sorted((e for e in efforts if e.race and e.confirmed and e.flat and e.best(gamma)), key=lambda e: e.day)
    index = real.fitness_index()

    errors = []
    for race in races:
        day = date.fromordinal(race.day)
        measured = [p for p in index if p["day"] <= day]
        pulse = real.pulse_endurance_speed(day)
        assert measured and pulse is not None, day
        errors.append(pulse / measured[-1]["speed"] - 1)
    figures = [f"{e:+.1%}" for e in errors]

    assert len(errors) >= 7, figures
    assert -0.04 <= statistics.mean(errors) <= 0.04, figures
    assert max(abs(e) for e in errors) <= 0.10, figures
