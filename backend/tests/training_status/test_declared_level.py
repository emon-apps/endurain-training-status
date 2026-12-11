"""A time or a speed the athlete gave: it places the level while nothing measured does, and weighs less after."""

import dataclasses
import json
from datetime import date, timedelta
from itertools import pairwise

import numpy as np
import pytest

from modules.training_status import predict, schema, service, status

from . import histories
from .helpers import TODAY, computation, nights
from .histories import END, GAMMA, HOUR_SPEED, LEVEL, RACE_SECONDS
from .test_contract import HEAD, sent
from .test_prediction_stability import incoherences, rest_day_moves
from .test_status_stable import rising_history


def stored(**fields) -> schema.DeclaredLevelRead:
    empty = {"race_kind": None, "race_seconds": None, "race_day": None, "vma_kmh": None, "vma_day": None}
    return schema.DeclaredLevelRead(**{**empty, **fields}, version=1)


def ten_k(day: date, seconds: float = RACE_SECONDS) -> list:
    """A 10 km the athlete says they ran, as the status reads it from the stored resource."""
    return service.declarations_of(stored(race_kind="10k", race_seconds=round(seconds), race_day=day))


def vma(day: date, kmh: float) -> list:
    return service.declarations_of(stored(vma_kmh=kmh, vma_day=day))


def shown(activities, day: date = END, declared=None, step: int = 7) -> dict:
    extra = {} if declared is None else {"declared": declared}
    body, _, _ = service.compute_status(
        histories.until(activities, day),
        histories.health(day),
        190.0,
        "profile",
        "male",
        day,
        history_step=step,
        **extra,
    )
    return json.loads(json.dumps(body, default=str))


def hour_pace(body: dict) -> float:
    return body["fitness"]["thresholds"]["60"]["pace"]


def width(race: dict) -> float:
    return race["high"] / race["low"]


def first_day(activities) -> date:
    return min(a.day for a in activities)


# ---- what the stored resource becomes for the engine -------------------------------------------------------------


def test_a_stored_time_and_vma_are_read_as_two_declarations():
    race_day, vma_day = date(2026, 3, 1), date(2026, 4, 1)
    found = service.declarations_of(
        stored(race_kind="10k", race_seconds=2700, race_day=race_day, vma_kmh=16.2, vma_day=vma_day)
    )

    assert found == [
        predict.Declaration(race_day.toordinal(), 2700.0, 10000.0 / 2700, 0.03),
        predict.Declaration(vma_day.toordinal(), 360.0, 4.5, 0.05),
    ]
    assert service.declarations_of(stored()) == []
    half = service.declarations_of(stored(race_kind="half", race_seconds=4955, race_day=race_day))
    assert half == [predict.Declaration(race_day.toordinal(), 4955.0, 21097.5 / 4955, 0.03)]


# ---- the filter itself -------------------------------------------------------------------------------------------


def test_a_declaration_replaces_the_generic_level_on_its_day_and_sets_no_reference():
    speed = 4.2
    days = predict.run_filter([], GAMMA, 0, 30, declared=[predict.Declaration(10, 2400.0, speed, 0.03)])

    assert days[9].level == pytest.approx(np.log(3.0))
    assert not days[9].declared
    assert days[10].level == pytest.approx(predict.implied_level(speed, 2400.0, GAMMA), abs=1e-12)
    assert days[-1].level == days[10].level
    assert all(d.declared and d.evidence_day is None and d.evidence is None for d in days[10:])
    assert all(d.slow_duration is None for d in days)


def test_a_declaration_before_the_first_day_starts_the_level_aged_by_the_days_since():
    speed = 4.2
    recent = predict.run_filter([], GAMMA, 0, 0, declared=[predict.Declaration(-30, 2400.0, speed, 0.03)])[0]
    old = predict.run_filter([], GAMMA, 0, 0, declared=[predict.Declaration(-400, 2400.0, speed, 0.03)])[0]
    sigma2 = 0.03**2 + predict.profile_sd(2400.0, predict.REFERENCE_S, GAMMA, predict.GAMMA_PRIOR[1]) ** 2

    assert recent.level == old.level == pytest.approx(predict.implied_level(speed, 2400.0, GAMMA), abs=1e-12)
    assert recent.sd**2 == pytest.approx(sigma2 + 30 * predict.DRIFT**2)
    assert old.sd**2 == pytest.approx(sigma2 + 400 * predict.DRIFT**2)
    assert recent.declared and recent.evidence_day is None


def test_a_declaration_on_a_measured_level_moves_it_part_of_the_way_and_sets_no_reference():
    race = predict.Effort(0, [(3600.0, HOUR_SPEED)], race=True, confirmed=True)
    above = predict.Declaration(100, 3600.0, HOUR_SPEED * 1.05, 0.03)
    days = predict.run_filter([race], GAMMA, 0, 120, declared=[above])
    gap = float(np.log(1.05))

    assert days[99].level == pytest.approx(LEVEL)
    assert 0 < days[100].level - LEVEL < 0.75 * gap
    assert days[-1].evidence_day == 0 and days[-1].evidence is race
    assert not any(d.declared for d in days)


def test_a_slower_declaration_weighs_no_more_than_a_disappointing_race():
    level_race = predict.Effort(0, [(3600.0, HOUR_SPEED)], race=True, confirmed=True)
    slower = HOUR_SPEED / 1.05
    race_below = predict.Effort(100, [(3600.0, slower)], race=True, confirmed=True)
    raced = predict.run_filter([level_race, race_below], GAMMA, 0, 100)[-1]
    said = predict.run_filter([level_race], GAMMA, 0, 100, declared=[predict.Declaration(100, 3600.0, slower, 0.03)])[
        -1
    ]

    assert said.level < LEVEL
    assert LEVEL - said.level <= LEVEL - raced.level + 1e-12
    assert said.level == pytest.approx(raced.level, abs=1e-9), "same weight as a race below at one hour"


# ---- the range of a declared level -------------------------------------------------------------------------------

HALF = predict.Declaration(0, 4955.0, 21097.5 / 4955.0, 0.03)
VMA = predict.Declaration(0, 360.0, 4.9, 0.05)


def population(days: list[predict.DayLevel], personal: bool = False) -> predict.LevelHistory:
    return predict.LevelHistory(GAMMA, personal, days)


def shown_5k(day_level: predict.DayLevel, history: predict.LevelHistory) -> tuple[float, float, float]:
    seconds, low, high = predict.race_prediction(day_level, "5k", history)
    return seconds, *predict.shown_range(seconds, low, high)


def test_a_half_given_alone_carried_to_the_5k_covers_a_lower_true_coefficient():
    """The error of the coefficient is one and the same from the half to the 5 km, not two through the hour.

    0.050 is chosen by computation: its true 5 km (1079.6 s) lies above the slow bound the two legs taken in
    quadrature give (1076.0 s) and under the one the single leg gives (1081.6 s). The athlete's own 0.047 stays
    out on the day of the declaration (1085.9 s), an accepted case of the real replay.
    """
    day = predict.run_filter([], GAMMA, 0, 0, declared=[HALF])[0]
    _, low, high = shown_5k(day, population([day]))
    true_gamma = 0.050
    truth = predict.race_time(predict.implied_level(HALF.speed, HALF.duration_s, true_gamma), 5000.0, true_gamma)

    assert low < truth < high, f"true 5 km {truth:.1f} s outside the shown range {low:.1f}-{high:.1f} s"


def test_widening_the_range_of_a_declared_level_leaves_the_predicted_time_where_it_was():
    below = HALF.speed * predict.endurance_ratio(1800.0, GAMMA) / predict.endurance_ratio(HALF.duration_s, GAMMA)
    training = [predict.Effort(day, [(1800.0, below * 0.95)]) for day in range(5, 40, 5)]
    days = predict.run_filter(training, GAMMA, 0, 40, declared=[HALF])
    history = population(days)
    implied = predict.implied_level(HALF.speed, HALF.duration_s, GAMMA)

    for day in (days[0], days[-1]):
        assert day.declared
        for name, metres in predict.RACE_DISTANCES.items():
            if name == "marathon":
                continue
            seconds, _, _ = predict.race_prediction(day, name, history)
            assert seconds == pytest.approx(predict.race_time(implied, metres, GAMMA), rel=1e-12)
    assert days[-1].level == pytest.approx(implied, abs=1e-12)


def test_without_a_declaration_the_range_carries_the_profile_from_the_hour_alone():
    training = [predict.Effort(day, [(1800.0, HOUR_SPEED * 0.97)]) for day in range(0, 40, 5)]
    days = predict.run_filter(training, GAMMA, 0, 40)
    history = population(days)

    for day in days:
        assert not day.declared
        for seconds in (1000.0, 2200.0, 4900.0, 10500.0):
            fast, slow = predict.profile_extras(day, seconds, history)
            assert fast == predict.profile_sd(seconds, predict.REFERENCE_S, GAMMA, history.gamma_sd)
            assert slow == predict.profile_sd(
                seconds, day.slow_duration or predict.REFERENCE_S, GAMMA, history.gamma_sd
            )


def test_with_a_coefficient_from_the_athlete_s_races_a_declared_level_keeps_its_range():
    day = predict.run_filter([], GAMMA, 0, 0, declared=[HALF])[0]
    personal = population([day], personal=True)
    seconds, low, high = predict.race_prediction(day, "5k", personal)
    extra = predict.profile_sd(seconds, predict.REFERENCE_S, GAMMA, personal.gamma_sd)
    expected = predict.interval(seconds, day.sd, day.sd_slow, extra, predict.RANGE_FLOOR["5k"], extra_slow=extra)

    assert (round(low, 2), round(high, 2)) == (round(expected[0], 2), round(expected[1], 2))
    _, low_population, high_population = predict.race_prediction(day, "5k", population([day]))
    assert high - low < high_population - low_population, "same coefficient spread, wider without the races"


def test_a_time_and_a_vma_given_together_widen_each_side_by_the_wider_of_the_two():
    both = predict.run_filter([], GAMMA, 0, 0, declared=[HALF, VMA])[0]
    half = predict.run_filter([], GAMMA, 0, 0, declared=[HALF])[0]
    vma_alone = predict.run_filter([], GAMMA, 0, 0, declared=[VMA])[0]
    history = population([both])

    for seconds in (1000.0, 2200.0, 10500.0):
        found = predict.profile_extras(both, seconds, history)
        apart = predict.profile_extras(half, seconds, history), predict.profile_extras(vma_alone, seconds, history)
        assert found == (max(apart[0][0], apart[1][0]), max(apart[0][1], apart[1][1]))
    # the half widens the 5 km more than the VMA does, which is what the half alone gives
    assert predict.profile_extras(both, 1000.0, history) == predict.profile_extras(half, 1000.0, history)
    assert predict.profile_extras(both, 10500.0, history) == predict.profile_extras(vma_alone, 10500.0, history)


def test_a_half_given_alone_widens_the_fast_side_of_the_5k_beyond_the_hour():
    day = predict.run_filter([], GAMMA, 0, 0, declared=[HALF])[0]
    history = population([day])
    seconds = predict.race_time(day.level, 5000.0, GAMMA)
    through_hour = predict.profile_sd(seconds, predict.REFERENCE_S, GAMMA, history.gamma_sd)

    fast, _ = predict.profile_extras(day, seconds, history)

    assert fast > through_hour * 1.1, f"fast side {fast:.4f}, through the hour {through_hour:.4f}"
    # on the same side of the hour as the half, the hour is the wider of the two
    longer = 10500.0
    assert predict.profile_extras(day, longer, history)[0] == predict.profile_sd(
        longer, predict.REFERENCE_S, GAMMA, history.gamma_sd
    )


def test_a_half_given_alone_widens_the_slow_side_of_the_5k_only_by_what_the_level_does_not_carry():
    day = predict.run_filter([], GAMMA, 0, 0, declared=[HALF])[0]
    history = population([day])
    assert day.slow_duration is None
    seconds = predict.race_time(day.level, 5000.0, GAMMA)
    along = predict.profile_sd(seconds, HALF.duration_s, GAMMA, history.gamma_sd)
    held = predict.profile_sd(HALF.duration_s, predict.REFERENCE_S, GAMMA, history.gamma_sd)

    _, slow = predict.profile_extras(day, seconds, history)

    assert slow == pytest.approx(np.sqrt(along**2 - held**2), rel=1e-9)
    assert slow < along


# ---- the status--------------------------------------------------------------------------------------------------


def test_without_a_declaration_nothing_changes():
    activities = histories.newcomer(60)
    assert shown(activities, declared=[]) == shown(activities)


def test_a_declaration_older_than_two_years_is_left_out():
    activities = histories.jogs()
    too_old = ten_k(END - timedelta(days=predict.DECLARED_MAX_AGE_DAYS + 1))
    assert shown(activities, declared=too_old) == shown(activities)


def test_a_declaration_two_years_old_to_the_day_is_taken_in():
    activities = histories.jogs()
    body = shown(activities, declared=ten_k(END - timedelta(days=predict.DECLARED_MAX_AGE_DAYS)))

    assert body["predictions"]["declared"] is True
    assert hour_pace(body) != hour_pace(shown(activities))


def test_a_declaration_dated_after_the_day_shown_is_left_out():
    activities = histories.jogs()
    assert shown(activities, END - timedelta(days=10), ten_k(END)) == shown(activities, END - timedelta(days=10))


@pytest.fixture(scope="module")
def jogger():
    activities = histories.jogs()
    before = first_day(activities) - timedelta(days=30)
    return activities, shown(activities), shown(activities, declared=ten_k(before))


def test_a_time_given_places_the_level_of_a_jogger(jogger):
    _, without, body = jogger
    ten, alone = body["predictions"]["races"]["10k"], without["predictions"]["races"]["10k"]

    assert ten["seconds"] == pytest.approx(RACE_SECONDS, rel=0.03)
    assert ten["low"] < RACE_SECONDS < ten["high"]
    assert alone["seconds"] is None, "alone, the jogger's level is not known"
    assert body["predictions"]["declared"] is True
    assert without["predictions"]["declared"] is False


def test_a_time_given_is_never_a_reference_time(jogger):
    _, _, body = jogger
    predictions = body["predictions"]

    assert body["fitness"]["verdict"]["code"] == "uncertain"
    assert predictions["reference"] is None
    assert predictions["reference_age_days"] is None
    assert predictions["reference_fresh"] is False
    assert predictions["evidence_day"] is None
    assert predictions["accuracy"]["races"] == 0


def test_a_time_given_puts_the_threshold_pace_before_the_easy_pace(jogger):
    _, without, body = jogger
    paces = body["suggestion"]["paces"]
    assert paces["threshold"] < paces["easy"]
    assert hour_pace(without) is None


def test_the_past_predictions_start_from_the_time_given(jogger):
    _, _, body = jogger
    first = body["predictions"]["history"][0]
    assert first["10k"] == pytest.approx(RACE_SECONDS, rel=0.01)


def test_the_status_with_a_declaration_is_what_the_schema_describes(jogger):
    _, _, body = jogger
    out = sent(schema.TrainingStatus, {**HEAD, **body})
    assert out["predictions"]["declared"] is True


def test_a_vma_given_places_the_level_less_tightly_than_a_time(jogger):
    activities, _, timed = jogger
    before = first_day(activities) - timedelta(days=30)
    kmh = HOUR_SPEED * predict.endurance_ratio(360.0, GAMMA) * 3.6
    body = shown(activities, declared=vma(before, kmh))

    assert hour_pace(body) == pytest.approx(1000 / HOUR_SPEED, rel=0.01)
    hour, by_time = body["fitness"]["thresholds"]["60"], timed["fitness"]["thresholds"]["60"]
    assert hour["pace_high"] / hour["pace_low"] > by_time["pace_high"] / by_time["pace_low"]
    assert width(body["predictions"]["races"]["10k"]) > width(timed["predictions"]["races"]["10k"])
    assert body["predictions"]["declared"] is True


def test_an_older_time_given_is_known_more_loosely(jogger):
    activities, _, recent = jogger
    old = shown(activities, declared=ten_k(first_day(activities) - timedelta(days=400)))
    assert width(old["predictions"]["races"]["10k"]) > width(recent["predictions"]["races"]["10k"])


def test_a_cyclist_s_time_replaces_the_generic_level_whatever_its_date():
    activities = histories.cyclist()
    declared_seconds = 2700
    body = shown(activities, declared=ten_k(END - timedelta(days=60), declared_seconds))
    ten = body["predictions"]["races"]["10k"]

    assert ten["seconds"] == pytest.approx(declared_seconds, rel=0.03)
    # nothing is left of the generic 3.0 m/s: mixed with it, the time would come out some 2 to 3 % slower
    assert ten["seconds"] == pytest.approx(declared_seconds, rel=0.001)
    said = predict.implied_level(10000 / declared_seconds, float(declared_seconds), GAMMA)
    assert hour_pace(body) == pytest.approx(1000 / np.exp(said), rel=0.002), "the level is the one the time implies"
    paces = body["suggestion"]["paces"]
    assert paces["threshold"] < paces["easy"]
    assert body["predictions"]["declared"] is True


def test_a_cyclist_s_time_given_after_real_runs_sets_the_predicted_time():
    """Real runs of 50 minutes carry their best stretches: the level is already read from them before the time."""
    activities = histories.cyclist(efforts={720: 3.2, 1200: 3.2, 1800: 3.2, 2700: 3.2})
    body = shown(activities, declared=ten_k(END - timedelta(days=60), 2700))

    assert body["predictions"]["races"]["10k"]["seconds"] == pytest.approx(2700, rel=0.03)
    paces = body["suggestion"]["paces"]
    assert paces["threshold"] < paces["easy"]


def test_a_cyclist_s_time_given_after_runs_that_read_a_level_takes_its_place():
    activities = histories.cyclist(efforts={720: 3.2, 1200: 3.2, 1800: 3.2, 2700: 3.2})
    comp = computation(activities, today=END)
    # the level the runs show, without the projection that stands for it until a time is given
    efforts = [dataclasses.replace(e, gap={}, run_speed=None) for e in comp.efforts()]
    first, last = comp.first_day.toordinal(), END.toordinal()
    said_day = (END - timedelta(days=60)).toordinal()
    declared = ten_k(END - timedelta(days=60), 2700)
    read = predict.run_filter(efforts, GAMMA, first, last)[said_day - first].level
    placed = predict.run_filter(efforts, GAMMA, first, last, declared=declared)[said_day - first].level
    given = predict.implied_level(10000 / 2700, 2700.0, GAMMA)

    assert read < given
    assert placed == pytest.approx(given, abs=1e-12), f"read {read:.4f}, placed {placed:.4f}, given {given:.4f}"


@pytest.mark.parametrize("runs_first", [False, True], ids=["before-the-runs", "after-runs-that-set-the-level"])
def test_a_time_given_too_fast_is_never_lowered_by_training_and_comes_down_with_a_race(runs_first):
    jogged = histories.jogs()
    first = first_day(jogged)
    if runs_first:
        # real runs carry their best stretches: the level is set from them before the time is given
        jogged = [dataclasses.replace(a, efforts={720: 3.2, 1200: 3.2, 1800: 3.2, 2700: 3.2}) for a in jogged]
    said_day = first + timedelta(days=30) if runs_first else first - timedelta(days=30)
    tempo_days = [first + timedelta(days=61 + 4 * k) for k in range(8)]
    race_day = END - timedelta(days=8)
    activities = [a for a in jogged if a.day not in tempo_days and a.day != race_day]
    activities += [histories.tempo(day, 8000 + k) for k, day in enumerate(tempo_days)]
    activities += [histories.race(race_day, 9000)]
    declared = ten_k(said_day, RACE_SECONDS / 1.08)

    # each day as it stood that day, the eve of the first training effort included
    start = max(first, said_day)
    days = [start + timedelta(days=k) for k in range((race_day - start).days)]
    assert tempo_days[0] - timedelta(days=1) in days
    paces = [hour_pace(shown(activities, day, declared)) for day in days]
    lowered = [
        f"{day}: {earlier:.2f} to {later:.2f} s/km"
        for day, (earlier, later) in zip(days[1:], pairwise(paces), strict=True)
        if later > earlier * (1 + 1e-9)
    ]
    assert not lowered, lowered
    assert paces[-1] < 1000 / HOUR_SPEED

    after = shown(activities, race_day, declared)
    assert hour_pace(after) > paces[-1]
    assert after["predictions"]["declared"] is False


def test_a_time_given_too_slow_rises_to_the_first_effort_above_it():
    jogged = histories.jogs()
    first = first_day(jogged)
    tempo_day = first + timedelta(days=61)
    activities = [a for a in jogged if a.day != tempo_day] + [histories.tempo(tempo_day, 8000)]
    declared = ten_k(first - timedelta(days=30), RACE_SECONDS * 1.08)

    before = shown(activities, tempo_day - timedelta(days=1), declared)
    after = shown(activities, declared=declared)
    assert hour_pace(after) < hour_pace(before)
    assert hour_pace(after) == pytest.approx(1000 / (0.97 * HOUR_SPEED), rel=0.005)
    assert after["predictions"]["declared"] is False


@pytest.fixture(scope="module")
def steady():
    """Two races at the level, the last one 30 days ago: a fresh reference time and a level read as stable."""
    runs = histories.constant(race_days_ago=100)
    second = END - timedelta(days=30)
    activities = [a for a in runs if a.day != second] + [histories.race(second, 9001)]
    return activities, shown(activities)


def test_a_time_given_moves_a_measured_level_part_of_the_way_and_proves_no_progress(steady):
    activities, without = steady
    body = shown(activities, declared=ten_k(END - timedelta(days=20), RACE_SECONDS / 1.05))
    move = float(np.log(hour_pace(without) / hour_pace(body)))

    assert 0 < move < 0.75 * float(np.log(1.05))
    assert body["predictions"]["evidence_day"] == without["predictions"]["evidence_day"] is not None
    assert body["predictions"]["gamma"] == without["predictions"]["gamma"]
    # the race 30 days ago is fresh: a rise taken from the time given alone would read as progress
    assert body["fitness"]["verdict"]["code"] == without["fitness"]["verdict"]["code"] == "stable"
    assert body["status"]["code"] == without["status"]["code"] != "productive"
    assert body["predictions"]["declared"] is False


def test_a_time_given_well_above_a_fresh_race_never_reads_as_rising(steady):
    activities, without = steady
    body = shown(activities, declared=ten_k(END - timedelta(days=20), RACE_SECONDS / 1.12))

    assert hour_pace(body) < hour_pace(without)
    assert body["fitness"]["verdict"]["code"] == without["fitness"]["verdict"]["code"] == "stable"


def at_the_level(first: int) -> list[predict.Effort]:
    """Ten training efforts at the level: the filter starts from them and reads no further ahead."""
    return [predict.Effort(first + k, [(3600.0, HOUR_SPEED)]) for k in range(10)]


def test_a_rise_proved_by_a_race_reads_as_rising_but_the_same_rise_given_does_not():
    fresh = [*at_the_level(0), predict.Effort(40, [(3600.0, HOUR_SPEED)], race=True, confirmed=True)]
    faster = HOUR_SPEED * 1.12
    raced = predict.run_filter(
        [*fresh, predict.Effort(60, [(3600.0, faster)], race=True, confirmed=True)], GAMMA, 0, 80
    )
    said = predict.run_filter(fresh, GAMMA, 0, 80, declared=[predict.Declaration(60, 3600.0, faster, 0.03)])

    assert status.level_verdict(raced)["code"] == "rising"
    assert said[-1].level > LEVEL
    assert said[-1].evidence_day == 40
    assert status.level_verdict(said)["code"] == "stable"


def test_a_race_that_brings_back_a_level_a_slower_declaration_took_down_is_no_rise():
    race = predict.Effort(0, [(3600.0, HOUR_SPEED)], race=True, confirmed=True)
    back = predict.Effort(70, [(3600.0, HOUR_SPEED)], race=True, confirmed=True)
    lower = predict.Declaration(60, 3600.0, HOUR_SPEED / 1.12, 0.03)
    days = predict.run_filter([race, back], GAMMA, 0, 80, declared=[lower])

    assert days[60].level < LEVEL
    assert days[-1].level == pytest.approx(LEVEL)
    assert status.level_verdict(days)["code"] == "stable"


def test_a_time_given_well_above_a_fresh_race_is_no_progress():
    comp = computation(rising_history(), nights())
    series = comp.daily_series()
    first, today = comp.first_day.toordinal(), TODAY.toordinal()
    fresh = [*at_the_level(first), predict.Effort(today - 30, [(3600.0, HOUR_SPEED)], race=True, confirmed=True)]
    faster = HOUR_SPEED * 1.12

    raced = predict.run_filter(
        [*fresh, predict.Effort(today - 20, [(3600.0, faster)], race=True, confirmed=True)], GAMMA, first, today
    )
    proven = comp.label(series, raced)
    assert proven["code"] == "productive"
    assert "performance_rising" in proven["reasons"]

    said = predict.run_filter(
        fresh, GAMMA, first, today, declared=[predict.Declaration(today - 20, 3600.0, faster, 0.03)]
    )
    assert said[-1].level > LEVEL
    given = comp.label(series, said)
    assert given["code"] == "building"
    assert "performance_rising" not in given["reasons"]


def test_the_level_change_shown_leaves_out_a_time_given():
    # the tempos of a newcomer place the level: a jogger's would be unknown 43 days back, and show no change
    activities = histories.newcomer()
    without = shown(activities)["status"]["level_change"]
    # faster than the newcomer's projection: the level the time places is above the one shown without it
    body = shown(activities, declared=ten_k(END - timedelta(days=20), RACE_SECONDS / 1.05))

    assert hour_pace(body) < hour_pace(shown(activities)), "the time given places the level"
    assert without is not None
    assert body["status"]["level_change"] == pytest.approx(without, abs=1e-9), (
        f"level change {body['status']['level_change']:.4f} instead of {without:.4f}"
    )


def test_a_first_race_below_the_projection_shows_no_fall_of_the_level():
    race_day = END - timedelta(days=10)
    activities = [a for a in histories.newcomer() if a.day != race_day] + [histories.race(race_day, 9000)]
    before = shown(activities, race_day - timedelta(days=1))
    body = shown(activities)

    assert hour_pace(body) > hour_pace(before), "the race is slower than the projection"
    assert body["status"]["level_change"] >= 0, f"level change {body['status']['level_change']:+.4f}"


def test_a_slower_time_given_takes_less_off_a_measured_level_than_the_same_race_run(steady):
    activities, without = steady
    day = END - timedelta(days=20)
    slower = RACE_SECONDS * 1.05
    said = shown(activities, declared=ten_k(day, slower))
    ran = dataclasses.replace(
        histories.race(day, 9100), minutes=slower / 60, moving_seconds=int(slower), hr_seconds={176: int(slower)}
    )
    raced = shown([a for a in activities if a.day != day] + [ran])

    assert hour_pace(without) < hour_pace(said) < hour_pace(raced)


@pytest.mark.parametrize(
    "activities", [pytest.param(histories.newcomer, id="newcomer"), pytest.param(histories.jogs, id="jogger")]
)
def test_a_time_given_before_the_first_run_makes_no_jump_on_a_rest_day(activities):
    runs = activities()
    body = shown(runs, declared=ten_k(first_day(runs) - timedelta(days=30)), step=1)
    found = rest_day_moves(body, runs)
    assert not found, f"{len(found)} moves:\n" + "\n".join(found[:30])
    found = incoherences(body)
    assert not found, f"{len(found)} incoherences:\n" + "\n".join(found[:30])


# ---- the reference effort ----------------------------------------------------------------------------------------

OLD_RACE = predict.Effort(0, [(3600.0, HOUR_SPEED)], race=True, confirmed=True)
SAID_DAY, EFFORT_DAY, LAST_DAY = 100, 150, 200
SPEED_1800 = HOUR_SPEED * predict.endurance_ratio(1800.0, GAMMA) / predict.endurance_ratio(3600.0, GAMMA)
VMA_AT_LEVEL = HOUR_SPEED * predict.endurance_ratio(360.0, GAMMA) / predict.endurance_ratio(3600.0, GAMMA)


def all_out(share: float) -> predict.Effort:
    """A training effort run all out at `share` of the level, on another duration than the race."""
    return predict.Effort(EFFORT_DAY, [(1800.0, SPEED_1800 * share)], maximal={1800.0})


def references(days: list[predict.DayLevel]) -> list[tuple]:
    return [(d.day, d.evidence_day, d.evidence, d.slow_duration) for d in days]


def assert_same_reference(said: list[predict.DayLevel], plain: list[predict.DayLevel]) -> None:
    moved = [(a, b) for a, b in zip(references(said), references(plain), strict=True) if a != b]
    assert not moved, f"{len(moved)} days off the reference without the declaration, first {moved[0]}"
    assert status.reference_age(said) == status.reference_age(plain)


def assert_same_verdict(said: list[predict.DayLevel], plain: list[predict.DayLevel]) -> None:
    verdicts = [
        (plain[k].day, status.level_verdict(said[: k + 1])["code"], status.level_verdict(plain[: k + 1])["code"])
        for k in range(len(plain))
    ]
    moved = [v for v in verdicts if v[1] != v[2]]
    assert not moved, f"{len(moved)} days with another verdict than without the declaration, first {moved[0]}"


@pytest.mark.parametrize(
    "declaration",
    [
        pytest.param(predict.Declaration(SAID_DAY, 3600.0, HOUR_SPEED / 1.12, 0.03), id="slower-time"),
        pytest.param(predict.Declaration(SAID_DAY, 360.0, VMA_AT_LEVEL / 1.12, 0.05), id="slower-vma"),
        pytest.param(predict.Declaration(SAID_DAY, 3600.0, HOUR_SPEED * 1.10, 0.03), id="faster-time"),
    ],
)
def test_a_declaration_never_makes_a_training_effort_the_reference(declaration):
    efforts = [OLD_RACE, all_out(0.997)]
    plain = predict.run_filter(efforts, GAMMA, 0, LAST_DAY)
    said = predict.run_filter(efforts, GAMMA, 0, LAST_DAY, declared=[declaration])

    assert plain[-1].evidence_day == 0, "without the declaration the old race stays the reference"
    assert said[-1].level != plain[-1].level
    assert_same_reference(said, plain)
    assert_same_verdict(said, plain)


@pytest.mark.parametrize(
    "declaration",
    [
        pytest.param(predict.Declaration(SAID_DAY, 3600.0, HOUR_SPEED / 1.10, 0.03), id="slower-time"),
        pytest.param(predict.Declaration(SAID_DAY, 3600.0, HOUR_SPEED * 1.10, 0.03), id="faster-time"),
    ],
)
def test_an_effort_that_sets_the_reference_without_a_declaration_still_sets_it_with_one(declaration):
    efforts = [OLD_RACE, all_out(1.03)]
    plain = predict.run_filter(efforts, GAMMA, 0, LAST_DAY)
    said = predict.run_filter(efforts, GAMMA, 0, LAST_DAY, declared=[declaration])

    assert plain[-1].evidence_day == EFFORT_DAY
    assert any(status.level_verdict(plain[: k + 1])["code"] != "uncertain" for k in range(len(plain)))
    assert_same_reference(said, plain)
    assert_same_verdict(said, plain)


def test_an_old_race_stays_the_reference_under_a_slower_time_given():
    activities = histories.constant(race_days_ago=240)
    without = shown(activities)
    body = shown(activities, declared=ten_k(END - timedelta(days=20), RACE_SECONDS * 1.12))
    keys = ("reference", "reference_age_days", "reference_fresh", "evidence_day")

    assert without["predictions"]["reference_fresh"] is False
    assert hour_pace(body) > hour_pace(without)
    assert {k: body["predictions"][k] for k in keys} == {k: without["predictions"][k] for k in keys}
    assert body["fitness"]["verdict"] == without["fitness"]["verdict"]


def test_the_reference_without_the_declaration_reads_the_level_lost_in_a_break():
    """A break takes the level down: an effort under the old level is above the one left, and becomes the reference."""
    usual = np.full(LAST_DAY + 1, 50.0)
    daily = usual.copy()
    # Back ten days before the effort: what comes back after a break of three months is still far from all of it.
    daily[50:140] = 0.0
    efforts = [OLD_RACE, all_out(0.95)]
    plain = predict.run_filter(efforts, GAMMA, 0, LAST_DAY, usual, daily)
    slower = predict.Declaration(SAID_DAY, 3600.0, HOUR_SPEED / 1.10, 0.03)
    said = predict.run_filter(efforts, GAMMA, 0, LAST_DAY, usual, daily, declared=[slower])

    assert plain[-1].declined > 0
    assert plain[-1].evidence_day == EFFORT_DAY
    assert_same_reference(said, plain)


# ---- a value given while nothing anchored the level --------------------------------------------------------------

RACE_METRES = {"10k": 10000.0, "half": 21097.5, "marathon": 42195.0}
FOUR_TIMES = ("5k", "10k", "half", "marathon")


def given_at(form: str, level: float, gamma: float, day: date, share: float = 1.0) -> list[predict.Declaration]:
    """`form` given at `level`, its time multiplied by `share`, or the speed of a VMA divided by it."""
    if form == "vma":
        return vma(day, float(np.exp(level)) * predict.endurance_ratio(360.0, gamma) * 3.6 / share)
    seconds = predict.race_time(level, RACE_METRES[form], gamma) * share
    return service.declarations_of(stored(race_kind=form, race_seconds=round(seconds), race_day=day))


def served_level(body: dict) -> float:
    return float(np.log(1000 / hour_pace(body)))


def implied(body: dict, declared: list[predict.Declaration]) -> float:
    return predict.implied_level(declared[0].speed, declared[0].duration_s, body["predictions"]["gamma"])


def times(body: dict) -> dict[str, float]:
    return {name: body["predictions"]["races"][name]["seconds"] for name in FOUR_TIMES}


@pytest.fixture(scope="module")
def runs_read():
    """Easy runs read with their pulse, no race: the level shown is the projection, above what the filter holds."""
    activities = histories.jogs_read()
    return activities, shown(activities, END - timedelta(days=1)), shown(activities)


@pytest.mark.parametrize("form", ["10k", "half", "marathon", "vma"])
@pytest.mark.parametrize("share", [1.0, 1.10, 1 / 1.05], ids=["at-the-eve", "10-percent-slower", "5-percent-faster"])
def test_a_value_given_today_on_runs_alone_places_the_level_it_implies(runs_read, form, share):
    activities, eve, _ = runs_read
    declared = given_at(form, served_level(eve), eve["predictions"]["gamma"], END, share)
    body = shown(activities, declared=declared)

    assert served_level(body) == pytest.approx(implied(body, declared), abs=1e-9)
    if form == "10k":
        assert body["predictions"]["races"]["10k"]["seconds"] == pytest.approx(declared[0].duration_s, rel=0.01)


@pytest.mark.parametrize("form", ["10k", "half", "marathon", "vma"])
def test_a_value_given_at_the_eve_s_prediction_moves_no_predicted_time(runs_read, form):
    activities, eve, without = runs_read
    body = shown(activities, declared=given_at(form, served_level(eve), eve["predictions"]["gamma"], END))
    # A marathon given counts as one run, which the marathon's own preparation reads.
    compared = [name for name in FOUR_TIMES if not (form == "marathon" and name == "marathon")]

    found, expected = times(body), times(without)
    assert {n: found[n] for n in compared} == pytest.approx({n: expected[n] for n in compared}, rel=1e-3)


def test_a_value_given_twenty_days_ago_starts_the_predicted_times_on_its_day(runs_read):
    activities, _, _ = runs_read
    said = END - timedelta(days=20)
    without = shown(activities, step=1)["predictions"]["history"]
    eve = next(p for p in without if p["day"] == (said - timedelta(days=1)).isoformat())
    declared = ten_k(said, eve["10k"] * 1.05)
    history = shown(activities, declared=declared, step=1)["predictions"]["history"]

    assert [p for p in history if p["day"] < said.isoformat()] == [p for p in without if p["day"] < said.isoformat()]
    after = [(p["day"], p["10k"]) for p in history if p["day"] >= said.isoformat()]
    assert after[0][0] == said.isoformat()
    assert after == [(day, pytest.approx(declared[0].duration_s, rel=1e-6)) for day, _ in after]


def test_a_time_given_under_the_level_the_runs_hold_mixes_in(runs_read):
    activities, _, without = runs_read
    declared = ten_k(END, 3500)
    body = shown(activities, declared=declared)

    assert implied(body, declared) < served_level(body) < served_level(without)
    # the 10 km time and the hour pace of the mix, pinned to the value it had
    found = (body["predictions"]["races"]["10k"]["seconds"], hour_pace(body))
    assert found == pytest.approx((3252.055632484411, 327.96411003205884), rel=1e-9)


def levels_of(activities, declared: list[predict.Declaration]) -> list[predict.DayLevel]:
    comp = status.StatusComputation(
        list(activities), histories.health(END), 190.0, "male", END, hr_max_source="profile"
    )
    comp.compute_loads()
    series = comp.daily_series()
    first, last = comp.first_day.toordinal(), END.toordinal()
    return predict.track_level(comp.efforts(), first, last, series["long"], series["daily"], declared).days


@pytest.mark.parametrize("share", [1 / 1.05, 1.0, 1.10], ids=["above", "at", "below"])
def test_the_day_of_a_value_given_on_runs_alone_is_no_progress(runs_read, share):
    activities, eve, _ = runs_read
    declared = given_at("10k", served_level(eve), eve["predictions"]["gamma"], END, share)
    days = levels_of(activities, declared)
    body = shown(activities, declared=declared)

    assert days[-2].projected and not days[-1].projected
    assert status.measured_change(days[-1], days[-2]) <= 1e-12
    assert body["fitness"]["verdict"]["code"] != "rising"


@pytest.mark.parametrize("days", [(-30, -10), (5, 8)], ids=["before-the-first-day", "on-days-of-the-history"])
def test_of_two_values_given_the_older_places_the_level_and_the_later_moves_it_part_of_the_way(days):
    older = predict.Declaration(days[0], 3600.0, HOUR_SPEED, 0.03)
    later = predict.Declaration(days[1], 3600.0, HOUR_SPEED * 1.05, 0.03)
    level = predict.run_filter([], GAMMA, 0, 10, declared=[older, later])[-1].level

    assert LEVEL + 1e-6 < level < predict.implied_level(later.speed, later.duration_s, GAMMA) - 1e-6


@pytest.mark.parametrize(
    ("declared", "served"),
    [
        pytest.param(
            ten_k(END - timedelta(days=20), RACE_SECONDS / 1.05), (2387.91932169916, 246.97233457207884), id="10k"
        ),
        pytest.param(
            vma(END - timedelta(days=20), VMA_AT_LEVEL * 1.05 * 3.6), (2412.6426178236275, 249.32197797405883), id="vma"
        ),
    ],
)
def test_a_value_given_on_a_level_a_race_placed_moves_it_part_of_the_way(steady, declared, served):
    """`served`: the 10 km time and the hour pace of the mix, pinned to the value it had."""
    activities, without = steady
    body = shown(activities, declared=declared)

    assert served_level(without) < served_level(body) < implied(body, declared) - 1e-6
    found = (body["predictions"]["races"]["10k"]["seconds"], hour_pace(body))
    assert found == pytest.approx(served, rel=1e-9)


def test_a_value_given_after_a_training_effort_placed_the_level_without_anchoring_it_replaces_it():
    efforts = [predict.Effort(k, [(3600.0, 3.5)]) for k in range(10)]
    efforts.append(predict.Effort(15, [(3600.0, 3.7)]))
    said = predict.Declaration(20, 3600.0, 4.0, 0.03)
    days = predict.run_filter(efforts, GAMMA, 0, 30, declared=[said])

    # the effort of day 15 placed the level after the first effort's day, and nothing anchored it
    assert days[14].held == pytest.approx(np.log(3.5), abs=1e-12)
    assert days[15].held == pytest.approx(np.log(3.7), abs=1e-12)
    assert not any(d.anchored or d.projected for d in days[:20])
    assert days[20].level == pytest.approx(predict.implied_level(4.0, 3600.0, GAMMA), abs=1e-9)


@pytest.mark.parametrize("margin", [0.005, -0.005], ids=["just-above", "just-below"])
def test_a_value_given_on_runs_alone_replaces_from_the_level_the_filter_holds_up(margin):
    activities = histories.jogs_read()
    comp = status.StatusComputation(
        list(activities), histories.health(END), 190.0, "male", END, hr_max_source="profile"
    )
    comp.compute_loads()
    series = comp.daily_series()
    first, last = comp.first_day.toordinal(), END.toordinal()
    plain = predict.track_level(comp.efforts(), first, last, series["long"], series["daily"])
    eve, today = plain.days[-2], plain.days[-1]
    target = eve.held + margin
    said = predict.Declaration(last, 360.0, float(np.exp(target)) * predict.endurance_ratio(360.0, plain.gamma), 0.05)
    served = predict.track_level(comp.efforts(), first, last, series["long"], series["daily"], [said]).days[-1].level

    assert eve.projected and eve.level > target + 0.01, "the projection is above both values"
    if margin > 0:
        assert served == pytest.approx(target, abs=1e-9)
    else:
        assert target + 1e-6 < served < today.held


def test_a_time_given_on_a_level_an_all_out_effort_alone_anchored_moves_it_part_of_the_way():
    efforts = [predict.Effort(k, [(3600.0, 3.5)]) for k in range(10)]
    efforts.append(predict.Effort(15, [(1200.0, 3.5 * predict.endurance_ratio(1200.0, GAMMA))], maximal={1200.0}))
    said = predict.Declaration(20, 3600.0, 4.0, 0.03)
    plain = predict.run_filter(efforts, GAMMA, 0, 30)
    days = predict.run_filter(efforts, GAMMA, 0, 30, declared=[said])

    assert not days[14].anchored and days[15].anchored
    assert not any(e.race for e in efforts)
    assert plain[20].level + 1e-6 < days[20].level < predict.implied_level(4.0, 3600.0, GAMMA) - 1e-6
