"""A level still at the population constant: no time, pace or threshold drawn from it, and easy runs only."""

import dataclasses
import json
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from modules.activities.activity_laps.contracts import ActivityLapRef
from modules.training_status import planned_run_utils, schema, service, status, suggest
from modules.training_status.contracts import PlannedRepeat

from . import histories
from .helpers import track
from .histories import END
from .test_contract import sent, synthetic
from .test_declared_level import ten_k

RACES = ("5k", "10k", "half", "marathon")
CAUSES = [
    pytest.param(histories.treadmill, id="no-distance"),
    pytest.param(histories.unsure_speed, id="unsure-speed"),
]
USER = uuid.UUID(int=71)
FOURTH = END + timedelta(weeks=1)  # the last week of its block


def shown(activities, day=END, **options) -> dict:
    body, _, _ = service.compute_status(
        histories.until(activities, day), histories.health(day), 190.0, "profile", "male", day, **options
    )
    return json.loads(json.dumps(body, default=str))


def planned_days(suggestion: dict) -> list[dict]:
    """This week's days in full, and the kind of each day of the weeks after it."""
    ahead = suggestion["ahead"]
    return [
        *suggestion["days"],
        *(ahead["next"]["days"] if ahead["next"] else []),
        *(d for week in ahead["outline"] for d in week["days"]),
    ]


def kinds(suggestion: dict) -> list[str]:
    return [d["kind"] for d in planned_days(suggestion)]


def unread_then(last: Callable[[date, int], status.Activity]) -> list[status.Activity]:
    """Sixty days of easy runs whose first ten carry efforts too short to read a level, then `last` five days ago."""
    first = END - timedelta(days=59)
    runs = [
        dataclasses.replace(histories.easy_run(first + timedelta(days=k), 1 + k), efforts={300: 4.0} if k < 20 else {})
        for k in range(0, 60, 2)
    ]
    day = END - timedelta(days=5)
    return sorted([a for a in runs if a.day != day] + [last(day, 9000)], key=lambda a: a.day)


@pytest.fixture(scope="module", params=CAUSES)
def unknown(request):
    activities = request.param()
    return activities, shown(activities)


def test_no_time_pace_or_threshold_is_drawn_from_the_constant(unknown):
    _, body = unknown
    predictions, fitness = body["predictions"], body["fitness"]

    assert predictions["level_known"] is False
    assert predictions["races"] == {race: dict.fromkeys(("seconds", "low", "high", "pace")) for race in RACES}
    assert predictions["marathon"]["parts"] == {}
    assert predictions["half"]["parts"] == {}
    assert {"experience", "marathons_run"} <= set(predictions["marathon"])
    assert predictions["history"] == []
    assert fitness["thresholds"] == {m: dict.fromkeys(("pace", "pace_low", "pace_high", "hr")) for m in ("30", "60")}
    assert fitness["threshold_history"] == []
    assert fitness["verdict"]["code"] == "uncertain"
    assert body["intensity"]["thresholds"]["lt2_speed"] is None
    assert body["balance"]["critical_pace"] is None
    fast = [a["fast_seconds"] for a in body["activities"] if a["fast_seconds"]]
    assert not fast, f"seconds counted fast above the constant's 30-minute speed: {fast[:5]}"
    paces = body["suggestion"]["paces"]
    assert (paces["threshold"], paces["vo2max_slow"], paces["vo2max_fast"]) == (None, None, None)
    assert paces["easy"] is not None
    assert body["status"]["level_change"] is None


def test_the_week_and_the_weeks_ahead_hold_easy_runs_and_an_easy_long_run(unknown):
    _, body = unknown
    suggestion = body["suggestion"]

    assert "quality" not in kinds(suggestion), kinds(suggestion)
    # the weeks ahead name only the kind of each day; this week's long run carries its session
    longs = [d for d in planned_days(suggestion) if d["kind"] == "long"]
    assert longs, "a long run is still planned"
    assert all(d.get("session") is None for d in longs), [d.get("session") for d in longs]
    reasons = [r["code"] for d in longs for r in d.get("reasons", [])]
    assert not {"long_steady", "long_surges", "long_hills"} & set(reasons), reasons


def test_a_newcomer_whose_tempos_place_the_level_keeps_predictions_and_sessions():
    body = shown(histories.newcomer(60))

    assert body["predictions"]["level_known"] is True
    assert body["predictions"]["races"]["10k"]["seconds"] > 0
    assert body["suggestion"]["paces"]["threshold"] is not None
    assert [d["kind"] for d in body["suggestion"]["days"]].count("quality") == 2


def test_a_cyclist_has_no_level_and_still_gets_seven_optional_easy_runs():
    # rides alone: the weekly run of `cyclist()` makes its day a habit, which is not optional
    body = shown([a for a in histories.cyclist() if a.sport == "cycling"])

    assert body["predictions"]["level_known"] is False
    days = body["suggestion"]["days"]
    assert [(d["kind"], d["optional"]) for d in days] == [("easy", True)] * 7


def test_three_running_days_in_the_last_week_of_a_block_still_hold_no_session():
    assert suggest.fourth_week(FOURTH)
    body = shown(histories.treadmill(last=FOURTH), FOURTH, runs_per_week=3)
    days = body["suggestion"]["days"]

    assert [d["day"] for d in days] == [(FOURTH + timedelta(days=k)).isoformat() for k in range(7)]
    assert "quality" not in kinds(body["suggestion"])


@pytest.mark.parametrize(
    "goal",
    [
        pytest.param(suggest.Goal(END + timedelta(days=30), 10000.0, "10k"), id="road"),
        pytest.param(suggest.Goal(END + timedelta(days=30), 25000.0, "trail", 800.0), id="trail"),
    ],
)
def test_a_race_aimed_at_waits_for_a_level_and_takes_effect_with_one(goal):
    activities = histories.treadmill()
    body = shown(activities, goal=goal)

    assert body["suggestion"].get("goal") is None
    assert not {"quality", "race"} & set(kinds(body["suggestion"])), kinds(body["suggestion"])

    said = shown(activities, goal=goal, declared=ten_k(activities[0].day - timedelta(days=30)))
    assert said["predictions"]["level_known"] is True
    assert said["suggestion"]["goal"]["day"] == goal.day.isoformat()
    assert {"quality", "race"} <= set(kinds(said["suggestion"])), kinds(said["suggestion"])


def test_a_time_given_ends_the_unknown_level_from_its_day_only():
    activities = histories.treadmill()
    said = END - timedelta(days=20)
    body = shown(activities, declared=ten_k(said))

    assert body["predictions"]["level_known"] is True
    assert body["predictions"]["races"]["10k"]["seconds"] > 0
    assert body["fitness"]["thresholds"]["60"]["pace"] > 0
    history = [p["day"] for p in body["predictions"]["history"]]
    paces = [p["day"] for p in body["fitness"]["threshold_history"]]
    assert history and paces
    assert min(history) >= said.isoformat(), f"predicted times before the time was given: {history[:3]}"
    assert min(paces) >= said.isoformat(), f"paces before the time was given: {paces[:3]}"
    # 43 days back, the level was still the constant
    assert body["status"]["level_change"] is None


def test_a_race_run_on_the_day_after_the_constant_is_not_counted_in_the_accuracy():
    body = shown(unread_then(histories.race))

    assert body["predictions"]["level_known"] is True
    assert body["predictions"]["accuracy"] == {"races": 0, "mean_error": None, "too_slow": 0}


def test_a_level_placed_within_six_weeks_does_not_read_as_a_rise_from_the_constant():
    body = shown(unread_then(histories.tempo))

    assert body["predictions"]["level_known"] is True
    assert body["predictions"]["reference_age_days"] == 5
    assert body["fitness"]["verdict"]["code"] == "stable"


def analysed(activities: list[status.Activity], run: status.Activity, **options) -> tuple[dict | None, dict | None]:
    """The analysis and the lap labels of a run, the status having been worked out on `activities`."""
    _, summaries, context = service.compute_status(
        activities, histories.health(END), 190.0, "profile", "male", END, **options
    )
    lap = ActivityLapRef(
        id=uuid.uuid4(),
        start_time=datetime(END.year, END.month, END.day, 8, tzinfo=UTC),
        total_elapsed_time=Decimal(600),
        total_timer_time=Decimal(600),
        total_distance=Decimal(2400),
        intensity=None,
        max_heart_rate=None,
        total_ascent=None,
    )
    row = MagicMock(day=run.day, sport="running", details={"lap_speeds": {str(lap.id): 4.0}})
    with (
        patch.object(service, "get_status"),
        patch.object(service, "fit_index", return_value={}),
        patch.object(service.activity_integration, "get_owned_activity_for_analysis", MagicMock()),
        patch.object(service, "load_track", lambda a, files, db: track(1800, speed=4.0)),
        patch.object(service.activity_track_integration, "get_correction", lambda i, db: None),
        patch.object(service.activity_laps_integration, "list_laps_for_derivation", lambda i, db: [lap]),
        patch.object(service.ts_crud, "get_analysis", lambda u, i, db: row),
        patch.object(service.ts_crud, "get_suggestions", lambda *args: {}),
        patch.dict(service._summaries),
        patch.dict(service._context),
    ):
        service.publish(USER, summaries, context, activities)
        return (
            service.activity_detail(USER, run.activity_id, MagicMock()),
            service.lap_labels(USER, run.activity_id, MagicMock()),
        )


def test_a_run_without_a_level_has_neither_critical_pace_nor_fast_laps():
    activities = histories.unsure_speed()
    detail, labels = analysed(activities, activities[-1])

    assert detail is not None
    assert detail["critical_pace"] is None
    assert detail["bouts"] == []
    assert labels == {"fast_pace": None, "laps": []}


def test_a_run_of_a_day_still_without_a_level_has_no_fast_laps_once_a_level_is_given():
    activities = histories.treadmill()
    declared = ten_k(END - timedelta(days=20))
    _, before = analysed(activities, activities[0], declared=declared)
    _, after = analysed(activities, activities[-1], declared=declared)

    assert before == {"fast_pace": None, "laps": []}
    assert after is not None and after["fast_pace"] is not None, "the run of a day with a level has its laps"


@pytest.mark.parametrize("cause", CAUSES)
def test_the_status_without_a_level_is_what_the_schema_describes_and_keeps_every_object(cause):
    out = sent(schema.TrainingStatus, synthetic(cause()))
    predictions, fitness = out["predictions"], out["fitness"]

    assert predictions["level_known"] is False
    # an app older than the server reads these without a guard
    assert set(predictions["races"]) == set(RACES)
    assert set(predictions["marathon"]) >= {"cost", "parts", "supported"}
    assert set(fitness["thresholds"]) == {"30", "60"}
    assert predictions["history"] == [] and fitness["threshold_history"] == []


def test_the_activity_detail_without_a_level_is_what_the_schema_describes():
    activities = histories.unsure_speed()
    body, summaries, _ = service.compute_status(activities, [], 190.0, "profile", "male", END)
    service.stamp_versions(body, summaries, {a.activity_id: 1 for a in activities})
    detail = {**summaries[activities[-1].activity_id], "critical_pace": None, "fast_min_seconds": 10, "bouts": []}
    assert sent(schema.ActivityDetail, detail)["critical_pace"] is None


def test_no_step_sent_to_the_watch_carries_a_pace():
    # with distances: a run recorded without one plans a long run of no minutes, which the watch refuses
    suggestion = shown(histories.unsure_speed())["suggestion"]
    runs = [planned_run_utils.planned_run(suggestion, date.fromisoformat(d["day"]), "en") for d in suggestion["days"]]

    steps = [
        (run.day, step)
        for run in runs
        if run is not None
        for top in run.steps
        for step in (top.steps if isinstance(top, PlannedRepeat) else [top])
    ]
    paced = [(day, step.kind) for day, step in steps if step.pace_slow is not None or step.pace_fast is not None]
    assert any(run is not None for run in runs)
    assert not paced, paced
