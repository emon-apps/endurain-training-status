"""The status of a user against real PostgreSQL: what it reads, when the cached one is served, and the activity pages.

``compute_status`` is replaced by a recorder, so that each read of the status is checked by what it hands over:
the profile, the analysed activities, the nights, the fatigue ratings, the settings, the plan, the goal race and
the state of mind. Each input of the cache key has a case where changing it alone, without dropping the cache, builds
the status again. Where the goal or the state of mind must shape the suggestion itself, the real ``compute_status``
runs over a synthetic history that stands in for ``load_inputs``.
"""

import dataclasses
import logging
import math
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

import core.exceptions as core_exceptions
import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.activities.activity_laps.models as lap_models
import modules.activities.activity_streams.constants as stream_constants
import modules.activities.activity_streams.models as stream_models
import modules.health.health_sleep.models as sleep_models
import modules.training_status.crud as ts_crud
import modules.training_status.integration_service as ts_integration
import modules.training_status.models as ts_models
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
import modules.users.users.models as users_models
from modules.training_status import analysis, laps, predict, strength, suggest
from tests._helpers.db import ensure_user
from tests.activities.activity_track.synthetic import STANDARD, session
from tests.training_status import histories

_USER = uuid.UUID(int=41)
_OTHER = uuid.UUID(int=42)
_ABSENT = uuid.UUID(int=43)
_NIGHTS = ts_service.RECENT_NIGHTS + 5
_HOUR_SPEED = 4.0
# below the speed of the recorded track part, so that part is a fast bout
_CRITICAL_SPEED = 3.0
_TIMED_SHARE = 0.8
_PRIVACY_FLAGS = (
    "hide_start_time",
    "hide_location",
    "hide_map",
    "hide_hr",
    "hide_power",
    "hide_cadence",
    "hide_elevation",
    "hide_speed",
    "hide_pace",
    "hide_laps",
    "hide_workout_sets_steps",
    "hide_gear",
)


class _Recorder:
    """Stands for ``compute_status``: keeps what it is handed and answers a fixed body."""

    def __init__(self) -> None:
        self.calls: list[SimpleNamespace] = []

    def __call__(
        self,
        activities,
        health,
        hr_max,
        hr_max_source,
        sex,
        today,
        easy_hr=None,
        history_step=7,
        paused=frozenset(),
        preferred=None,
        moves=None,
        goal=None,
        *,
        strength_enabled=True,
        strength_equipment=(),
        strength_days=None,
        intent="normal",
        recorded_roles=None,
        runs_per_week=None,
        declared=(),
        recorded_goal_mains=None,
        focus=None,
        kept_weeks=None,
    ):
        self.calls.append(
            SimpleNamespace(
                activities=activities,
                health=health,
                hr_max=hr_max,
                hr_max_source=hr_max_source,
                sex=sex,
                today=today,
                easy_hr=easy_hr,
                paused=paused,
                preferred=preferred,
                moves=moves,
                goal=goal,
                strength_enabled=strength_enabled,
                strength_equipment=strength_equipment,
                strength_days=strength_days,
                intent=intent,
                recorded_roles=recorded_roles,
                runs_per_week=runs_per_week,
                declared=declared,
                recorded_goal_mains=recorded_goal_mains,
                focus=focus,
                kept_weeks=kept_weeks,
            )
        )
        summaries = {
            a.activity_id: {"activity_id": a.activity_id, "day": a.day.isoformat(), "name": a.name} for a in activities
        }
        context = {
            "critical_speed": _CRITICAL_SPEED,
            "hr_max": hr_max,
            "levels": {a.day.toordinal(): math.log(_HOUR_SPEED) for a in activities},
        }
        return {"status": {"code": "maintaining"}, "suggestion": {}}, summaries, context


_COMPUTE = ts_service.compute_status


@pytest.fixture(autouse=True)
def recorder():
    recording = _Recorder()
    with patch.object(ts_service, "compute_status", recording), patch.object(ts_service, "fit_index", lambda: {}):
        yield recording
    for state in (ts_service._cache, ts_service._summaries, ts_service._context, ts_service._building):
        state.clear()
    ts_service._running.clear()
    ts_service._passing.clear()


def _day(days_ago: int) -> date:
    return date.today() - timedelta(days=days_ago)


def _activity(factory, user_id: uuid.UUID, days_ago: int, name: str, rpe: int | None = None) -> uuid.UUID:
    day = _day(days_ago)
    start = datetime(day.year, day.month, day.day, 8, tzinfo=UTC)
    with factory() as db:
        activity = activity_crud.create_activity(
            activity_contracts.ActivityCore(
                user_id=user_id,
                name=name,
                distance=8000,
                activity_type=1,
                start_time=start.isoformat(),
                end_time=(start + timedelta(minutes=40)).isoformat(),
                timezone="UTC",
                total_elapsed_time=2400.0,
                total_timer_time=2400.0,
                workout_rpe=rpe,
                visibility=0,
                **{flag: False for flag in _PRIVACY_FLAGS},
            ),
            db,
        )
        db.commit()
        assert activity.id is not None
        return activity.id


def _analysis(
    factory,
    user_id: uuid.UUID,
    activity_id: uuid.UUID,
    days_ago: int,
    *,
    is_race: bool | None = None,
    ignore_effort: bool = False,
    engine_version: int = analysis.ENGINE_VERSION,
) -> None:
    with factory() as db:
        db.add(
            ts_models.TrainingStatusActivity(
                activity_id=activity_id,
                user_id=user_id,
                engine_version=engine_version,
                analysed_at=datetime.now(UTC) - timedelta(hours=1),
                day=_day(days_ago),
                sport="running",
                sub_sport="trail",
                hr_source="optical",
                minutes=41.5,
                moving_seconds=2350,
                distance=8100.0,
                ascent=12.0,
                hr_score=0.91,
                speed_score=0.87,
                gap_factor=1.03,
                is_race=is_race,
                ignore_effort=ignore_effort,
                details={"stopped_share": 0.25, "hr_flags": {"dropout": 30}},
            )
        )
        db.commit()


def _night(days_ago: int) -> tuple[int, int, int]:
    """Sleep seconds, resting heart rate and HRV of the night a number of days ago."""
    return 26000 + 10 * days_ago, 45 + days_ago % 4, 55 + days_ago % 6


def _scene_goal() -> ts_schema.Goal:
    return ts_schema.Goal(day=_day(-30), kind="10k", distance_m=10000.0, ascent_m=None, target_seconds=None)


@pytest.fixture
def scene(pg_factory) -> SimpleNamespace:
    """An athlete with three analysed runs, nights, ratings, settings, a pause, a plan and a goal; and a neighbour."""
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        user = db.get_one(users_models.Users, _USER)
        user.max_heart_rate, user.birthdate, user.gender = 181, date(1985, 3, 2), "female"
        db.commit()
    tempo = _activity(pg_factory, _USER, 5, "Tempo", rpe=70)
    race = _activity(pg_factory, _USER, 12, "10 km race")
    easy = _activity(pg_factory, _USER, 20, "Easy", rpe=30)
    theirs = _activity(pg_factory, _OTHER, 5, "Their run", rpe=90)
    _analysis(pg_factory, _USER, tempo, 5)
    _analysis(pg_factory, _USER, race, 12, is_race=True)
    _analysis(pg_factory, _USER, easy, 20, ignore_effort=True)
    _analysis(pg_factory, _OTHER, theirs, 5)
    with pg_factory() as db:
        # first, so that a read without the user filter would find the neighbour's
        db.add(ts_models.TrainingStatusSettings(user_id=_OTHER, easy_hr=120))
        db.commit()
    with pg_factory() as db:
        for days_ago in range(_NIGHTS):
            seconds, resting, hrv = _night(days_ago)
            if days_ago == 3:
                # a night the watch measured nothing of
                seconds, resting, hrv = 0, 0, None
            db.add(
                sleep_models.HealthSleep(
                    user_id=_USER,
                    date=_day(days_ago),
                    total_sleep_seconds=seconds,
                    resting_heart_rate=resting,
                    avg_overnight_hrv=hrv,
                )
            )
        db.add(sleep_models.HealthSleep(user_id=_OTHER, date=_day(0), resting_heart_rate=70, avg_overnight_hrv=20))
        db.add(ts_models.TrainingStatusFatigue(user_id=_USER, date=_day(1), rating=2))
        db.add(ts_models.TrainingStatusFatigue(user_id=_USER, date=_day(60), rating=4))
        db.add(ts_models.TrainingStatusFatigue(user_id=_OTHER, date=_day(1), rating=5))
        db.add(ts_models.TrainingStatusSettings(user_id=_USER, easy_hr=150))
        db.commit()
    with pg_factory() as db:
        pause = ts_crud.create_pause(_USER, _day(2), db)
        ts_crud.save_session_days(
            _USER, ts_schema.SessionDays(vo2max=2, threshold=None, hills=4, runs_per_week=None), '"0"', db
        )
        ts_crud.save_goal(_USER, _scene_goal(), '"0"', db)
        move = ts_crud.replace_move(_USER, suggest.monday(date.today()), "long", date.today(), db)
        db.commit()
    return SimpleNamespace(tempo=tempo, race=race, easy=easy, theirs=theirs, pause=pause, move=move)


def _build(pg_factory, user_id: uuid.UUID = _USER) -> dict[str, Any]:
    with pg_factory() as db:
        return ts_service.build_status(user_id, db)


def _status(pg_factory) -> dict[str, Any]:
    with pg_factory() as db:
        return ts_service.get_status(_USER, db)


def test_the_status_reads_the_athlete_profile_and_settings(pg_factory, scene, recorder):
    out = _build(pg_factory)

    (call,) = recorder.calls
    assert (call.hr_max, call.hr_max_source, call.sex, call.easy_hr) == (181.0, "profile", "female", 150)
    assert out["activities_total"] == 3
    assert out["activities_pending"] == 0


@pytest.mark.parametrize(("stored", "sex"), [("male", "male"), ("unspecified", "male")])
def test_any_other_gender_reads_as_male(pg_factory, scene, recorder, stored, sex):
    with pg_factory() as db:
        db.get_one(users_models.Users, _USER).gender = stored
        db.commit()
    _build(pg_factory)
    assert recorder.calls[0].sex == sex


def test_without_a_profile_value_the_heart_rate_comes_from_the_age(pg_factory, scene, recorder):
    with pg_factory() as db:
        db.get_one(users_models.Users, _USER).max_heart_rate = None
        db.commit()
    _build(pg_factory)
    expected, _ = ts_service.hr_max_for(SimpleNamespace(max_heart_rate=None, birthdate=date(1985, 3, 2)))
    assert (recorder.calls[0].hr_max, recorder.calls[0].hr_max_source) == (expected, "age")


def test_the_status_reads_each_analysed_activity_of_the_athlete(pg_factory, scene, recorder):
    _build(pg_factory)

    read = {
        a.activity_id: (a.name, a.day, a.start, a.rpe, a.is_race, a.ignored, a.stopped_share, a.hr_flags, a.ascent)
        for a in recorder.calls[0].activities
    }
    start = {days: datetime.combine(_day(days), datetime.min.time(), UTC).replace(hour=8) for days in (5, 12, 20)}
    common = (0.25, {"dropout": 30}, 12.0)
    assert read == {
        scene.tempo: ("Tempo", _day(5), start[5], 7.0, None, False, *common),
        scene.race: ("10 km race", _day(12), start[12], None, True, False, *common),
        scene.easy: ("Easy", _day(20), start[20], 3.0, None, True, *common),
    }
    tempo = next(a for a in recorder.calls[0].activities if a.activity_id == scene.tempo)
    assert (
        tempo.sport,
        tempo.sub_sport,
        tempo.hr_source,
        tempo.minutes,
        tempo.moving_seconds,
        tempo.distance,
        tempo.hr_score,
        tempo.speed_score,
        tempo.gap_factor,
    ) == ("running", "trail", "optical", 41.5, 2350, 8100.0, 0.91, 0.87, 1.03)


def test_an_analysis_by_an_older_engine_is_not_read(pg_factory, scene, recorder):
    # enough analysed runs that one left to analyse again does not hold the status back
    for days_ago in range(30, 47):
        _analysis(pg_factory, _USER, _activity(pg_factory, _USER, days_ago, "Filler"), days_ago)
    older = _activity(pg_factory, _USER, 50, "Analysed by an older engine")
    _analysis(pg_factory, _USER, older, 50, engine_version=analysis.ENGINE_VERSION - 1)

    out = _build(pg_factory)

    assert out["activities_pending"] == 1
    (call,) = recorder.calls
    read = {a.activity_id for a in call.activities}
    assert len(read) == 20
    assert older not in read


def test_an_analysis_whose_activity_is_gone_from_the_owner_s_list_is_skipped(pg_factory, scene):
    # the activity deleted between the read of the analyses and the read of the activities
    read_refs = ts_service.activity_integration.list_owned_activities_for_status

    def without_the_race(user_id: uuid.UUID, db: Session) -> list[activity_contracts.ActivityStatusRef]:
        return [ref for ref in read_refs(user_id, db) if ref.id != scene.race]

    with (
        patch.object(ts_service.activity_integration, "list_owned_activities_for_status", without_the_race),
        pg_factory() as db,
    ):
        activities, _, versions = ts_service.load_inputs(_USER, db)

    assert {(a.activity_id, a.name) for a in activities} == {(scene.tempo, "Tempo"), (scene.easy, "Easy")}
    assert versions == {scene.tempo: 1, scene.easy: 1}


def test_the_status_reads_every_night_and_fatigue_rating_of_the_athlete(pg_factory, scene, recorder):
    _build(pg_factory)

    health = {h.day: (h.sleep_seconds, h.resting_hr, h.hrv, h.fatigue) for h in recorder.calls[0].health}
    expected: dict[date, tuple[Any, ...]] = {}
    for days_ago in range(_NIGHTS):
        seconds, resting, hrv = _night(days_ago)
        expected[_day(days_ago)] = (float(seconds), float(resting), float(hrv), None)
    expected[_day(3)] = (None, None, None, None)
    expected[_day(1)] = (*expected[_day(1)][:3], 2)
    expected[_day(60)] = (None, None, None, 4)
    assert health == expected


def test_a_cleared_fatigue_rating_is_built_as_a_day_without_one(pg_factory, scene, recorder):
    _build(pg_factory)
    with pg_factory() as db:
        ts_service.set_fatigue_rating(_USER, _day(60), ts_schema.FatigueLevel(rating=None), db, if_match='"1"')
    with pg_factory() as db:
        ratings = ts_crud.get_fatigue_ratings(_USER, db)
    _build(pg_factory)

    assert [(r.date, r.rating) for r in ratings] == [(_day(1), 2)]
    rated, cleared = ({h.day: h for h in call.health} for call in recorder.calls)
    assert rated[_day(60)].fatigue == 4
    # the day has no night either: once its rating is cleared, nothing of it reaches the engine
    assert _day(60) not in cleared
    assert {day: h.fatigue for day, h in cleared.items()} == {
        day: h.fatigue for day, h in rated.items() if day != _day(60)
    }


def test_the_status_reads_the_pause_and_the_plan(pg_factory, scene, recorder):
    out = _build(pg_factory)

    call = recorder.calls[0]
    assert {_day(2), _day(1), date.today()} <= call.paused
    assert call.preferred == {"vo2max": 2, "hills": 4}
    assert call.moves == {"long": date.today()}
    assert out["pause"]["id"] == str(scene.pause.id)
    assert out["suggestion"]["moves"] == [scene.move.model_dump(mode="json")]


def test_the_status_hands_a_moved_strength_session_to_the_week(pg_factory, scene, recorder):
    sunday = suggest.monday(date.today()) + timedelta(days=6)
    with pg_factory() as db:
        ts_crud.replace_move(_USER, suggest.monday(date.today()), "strength_a", sunday, db)
        db.commit()

    _build(pg_factory)

    (call,) = recorder.calls
    assert call.moves == {"long": date.today(), "strength_a": sunday}


def test_the_status_reads_the_strength_settings_of_the_athlete_alone(pg_factory, scene, recorder):
    with pg_factory() as db:
        ts_crud.save_strength_settings(
            _USER,
            ts_schema.StrengthSettings(enabled=True, equipment=["dumbbells", "bench"], day_a=None, day_b=3),
            '"0"',
            db,
        )
        ts_crud.save_strength_settings(
            _OTHER, ts_schema.StrengthSettings(enabled=True, equipment=["barbell"], day_a=1, day_b=5), '"0"', db
        )
        db.commit()

    _build(pg_factory)

    (call,) = recorder.calls
    assert list(call.strength_equipment) == ["bench", "dumbbells"]
    assert call.strength_days == {"b": 3}


def test_a_status_without_strength_settings_is_built_with_no_equipment_and_no_day(pg_factory, scene, recorder):
    _build(pg_factory)

    (call,) = recorder.calls
    assert list(call.strength_equipment) == []
    assert not call.strength_days
    assert call.strength_enabled is True


def test_strength_switched_off_is_read_back_and_handed_to_the_status(pg_factory, scene, recorder):
    with pg_factory() as db:
        ts_service.set_strength_settings(
            _USER,
            ts_schema.StrengthSettings(enabled=False, equipment=["bench"], day_a=1, day_b=None),
            db,
            if_match='"0"',
        )
    with pg_factory() as db:
        read = ts_service.read_strength_settings(_USER, db)

    _build(pg_factory)

    assert (read.enabled, read.equipment, read.day_a, read.version) == (False, ["bench"], 1, 1)
    (call,) = recorder.calls
    assert call.strength_enabled is False


def test_the_running_days_set_are_handed_to_the_status(pg_factory, scene, recorder):
    _build(pg_factory)
    with pg_factory() as db:
        ts_service.set_session_days(
            _USER, ts_schema.SessionDays(vo2max=2, threshold=None, hills=4, runs_per_week=5), db, if_match='"1"'
        )

    _build(pg_factory)

    first, second = recorder.calls
    assert (first.runs_per_week, second.runs_per_week) == (None, 5)


def test_the_next_status_carries_the_strength_settings_saved_without_the_invalidation(pg_factory, scene, recorder):
    _status(pg_factory)

    with patch.object(ts_service, "invalidate"), pg_factory() as db:
        ts_service.set_strength_settings(
            _USER,
            ts_schema.StrengthSettings(enabled=True, equipment=["kettlebell"], day_a=2, day_b=None),
            db,
            if_match='"0"',
        )
    _status(pg_factory)

    assert [list(call.strength_equipment) for call in recorder.calls] == [[], ["kettlebell"]]
    assert recorder.calls[-1].strength_days == {"a": 2}


def test_the_status_keeps_what_the_activity_pages_need(pg_factory, scene):
    _build(pg_factory)

    assert set(ts_service._summaries[_USER]) == {scene.tempo, scene.race, scene.easy}
    assert ts_service._context[_USER]["critical_speed"] == _CRITICAL_SPEED


def test_the_status_of_a_missing_user_is_not_found(pg_factory, scene):
    with pg_factory() as db, pytest.raises(core_exceptions.NotFoundError):
        ts_service.build_status(_ABSENT, db)
    with pg_factory() as db, pytest.raises(core_exceptions.NotFoundError):
        ts_service.get_status(_ABSENT, db)


def test_an_unchanged_status_is_served_from_the_cache(pg_factory, scene, recorder):
    first = _status(pg_factory)
    assert _status(pg_factory) is first
    assert len(recorder.calls) == 1


def _set_user(**values: Any) -> Callable[[Session, SimpleNamespace], None]:
    def change(db: Session, scene: SimpleNamespace) -> None:
        db.execute(update(users_models.Users).where(users_models.Users.id == _USER).values(**values))

    return change


def _set_night(days_ago: int, **values: Any) -> Callable[[Session, SimpleNamespace], None]:
    def change(db: Session, scene: SimpleNamespace) -> None:
        db.execute(
            update(sleep_models.HealthSleep)
            .where(sleep_models.HealthSleep.user_id == _USER, sleep_models.HealthSleep.date == _day(days_ago))
            .values(**values)
        )

    return change


def _set_tempo(**values: Any) -> Callable[[Session, SimpleNamespace], None]:
    def change(db: Session, scene: SimpleNamespace) -> None:
        db.execute(
            update(ts_models.TrainingStatusActivity)
            .where(ts_models.TrainingStatusActivity.activity_id == scene.tempo)
            .values(**values)
        )

    return change


def _add(make: Callable[[], Any]) -> Callable[[Session, SimpleNamespace], None]:
    def change(db: Session, scene: SimpleNamespace) -> None:
        db.add(make())

    return change


# Each changes one input of the cache key, without dropping the cache.
_CHANGES: dict[str, Callable[[Session, SimpleNamespace], Any]] = {
    "analysed again": _set_tempo(analysed_at=datetime.now(UTC)),
    "an older night, the recent ones unchanged": _add(
        lambda: sleep_models.HealthSleep(user_id=_USER, date=_day(_NIGHTS + 10), resting_heart_rate=50)
    ),
    "a recent night's HRV corrected": _set_night(1, avg_overnight_hrv=99),
    "a recent night's sleep corrected": _set_night(4, total_sleep_seconds=12345),
    "a recent night's resting heart rate corrected": _set_night(6, resting_heart_rate=70),
    "a fatigue rating": _add(lambda: ts_models.TrainingStatusFatigue(user_id=_USER, date=_day(8), rating=3)),
    "a run marked as not a race": _set_tempo(is_race=False),
    "the profile heart rate": _set_user(max_heart_rate=182),
    "the birthdate": _set_user(birthdate=date(1986, 3, 2)),
    "the gender": _set_user(gender="male"),
    "a pause": _add(lambda: ts_models.TrainingStatusPause(user_id=_USER, first_day=_day(30), last_day=_day(28))),
    "the preferred days": lambda db, scene: ts_crud.save_session_days(
        _USER, ts_schema.SessionDays(vo2max=None, threshold=None, hills=None, runs_per_week=None), '"1"', db
    ),
    "a moved session": lambda db, scene: ts_crud.replace_move(
        _USER, suggest.monday(date.today()), "main", date.today(), db
    ),
    "the strength settings": lambda db, scene: ts_crud.save_strength_settings(
        _USER, ts_schema.StrengthSettings(enabled=True, equipment=["bench"], day_a=None, day_b=None), '"0"', db
    ),
    # the same day, so that only the version tells the two goals apart
    "the goal": lambda db, scene: ts_crud.save_goal(
        _USER,
        ts_schema.Goal(day=_day(-30), kind="half", distance_m=21097.5, ascent_m=None, target_seconds=None),
        '"1"',
        db,
    ),
    "the state of mind": lambda db, scene: ts_crud.save_intent(
        _USER, ts_schema.Intent(intent="performance"), '"0"', db
    ),
    "the chosen quality": lambda db, scene: ts_crud.save_focus(
        _USER, ts_schema.Focus(quality="hills", weeks=4), suggest.monday(date.today()), '"0"', db
    ),
    "the declared level": lambda db, scene: ts_crud.save_declared_level(
        _USER,
        ts_schema.DeclaredLevel(race_kind=None, race_seconds=None, race_day=None, vma_kmh=16.0, vma_day=_day(3)),
        '"0"',
        db,
    ),
}


@pytest.mark.parametrize("change", list(_CHANGES))
def test_a_changed_input_builds_the_cached_status_again(pg_factory, scene, change):
    first = _status(pg_factory)
    assert _status(pg_factory) is first

    with pg_factory() as db:
        _CHANGES[change](db, scene)
        db.commit()

    again = _status(pg_factory)
    assert again is not first
    assert _status(pg_factory) is again


@pytest.mark.parametrize(
    ("kind", "metres", "climb", "handed_climb", "target"),
    [("trail", 42000.0, 2100.0, 2100.0, None), ("half", 21097.5, None, 0.0, 5400)],
)
def test_the_status_hands_the_stored_goal_to_the_engine(
    pg_factory, scene, recorder, kind, metres, climb, handed_climb, target
):
    _build(pg_factory)
    with pg_factory() as db:
        goal = ts_schema.Goal(day=_day(-40), kind=kind, distance_m=metres, ascent_m=climb, target_seconds=target)
        ts_service.set_goal(_USER, goal, db, if_match='"1"')
    _build(pg_factory)

    assert [call.goal for call in recorder.calls] == [
        suggest.Goal(_day(-30), 10000.0, "10k"),
        suggest.Goal(_day(-40), metres, kind, handed_climb, target_seconds=target),
    ]


def test_a_goal_whose_day_has_passed_is_still_handed_to_the_engine(pg_factory, scene, recorder):
    # six weeks on, the engine still keeps the race's taper weeks out of the usual load
    with pg_factory() as db:
        db.execute(update(ts_models.TrainingStatusGoal).values(day=_day(42)))
        db.commit()
    _build(pg_factory)

    assert recorder.calls[0].goal == suggest.Goal(_day(42), 10000.0, "10k")


def test_the_status_hands_the_stored_state_of_mind_to_the_engine(pg_factory, scene, recorder):
    _build(pg_factory)
    with pg_factory() as db:
        ts_service.set_intent(_OTHER, ts_schema.Intent(intent="maintain"), db, if_match='"0"')
        ts_service.set_intent(_USER, ts_schema.Intent(intent="performance"), db, if_match='"0"')
    _build(pg_factory)

    assert [call.intent for call in recorder.calls] == ["normal", "performance"]


def _focus_row(user_id: uuid.UUID, quality: str | None, weeks: int | None, first_day: date | None) -> Any:
    return ts_models.TrainingStatusFocus(user_id=user_id, quality=quality, weeks=weeks, first_day=first_day)


def test_the_status_hands_the_running_choice_to_the_engine(pg_factory, scene, recorder):
    monday = suggest.monday(date.today())
    _build(pg_factory)
    with pg_factory() as db:
        ts_service.set_focus(_OTHER, ts_schema.Focus(quality="threshold", weeks=5), db, if_match='"0"')
        ts_service.set_focus(_USER, ts_schema.Focus(quality="hills", weeks=3), db, if_match='"0"')
    _build(pg_factory)

    assert [call.focus for call in recorder.calls] == [None, suggest.Focus("hills", monday, 3)]


@pytest.mark.parametrize(
    ("quality", "weeks", "weeks_ago"),
    [pytest.param("vo2max", 2, 2, id="ended"), pytest.param(None, None, None, id="cleared")],
)
def test_an_ended_or_cleared_choice_is_not_handed_to_the_engine(pg_factory, scene, recorder, quality, weeks, weeks_ago):
    first_day = None if weeks_ago is None else suggest.monday(date.today()) - timedelta(weeks=weeks_ago)
    with pg_factory() as db:
        db.add(_focus_row(_USER, quality, weeks, first_day))
        db.commit()
    _build(pg_factory)

    assert recorder.calls[0].focus is None


def test_a_status_cached_on_the_last_day_of_a_choice_is_built_again_the_day_after(pg_factory, scene, recorder):
    """The version does not move when a choice ends: the day in the cache key builds the status again."""
    monday = suggest.monday(date.today())
    last_day = monday + timedelta(days=6)
    shift = [last_day - date.today()]

    class Clock(date):
        @classmethod
        def today(cls) -> date:
            return date.today() + shift[0]

    with patch.object(ts_service, "date", Clock):
        # saved on the Sunday, so that its week is counted from the Monday whatever day the test runs
        with pg_factory() as db:
            ts_service.set_focus(_USER, ts_schema.Focus(quality="threshold", weeks=1), db, if_match='"0"')
        first = _status(pg_factory)
        assert _status(pg_factory) is first
        shift[0] += timedelta(days=1)
        again = _status(pg_factory)

    assert again is not first
    assert [(call.today, call.focus) for call in recorder.calls] == [
        (last_day, suggest.Focus("threshold", monday, 1)),
        (last_day + timedelta(days=1), None),
    ]


def test_the_status_hands_the_stored_declared_level_to_the_engine(pg_factory, scene, recorder):
    _build(pg_factory)
    stored = ts_schema.DeclaredLevel(
        race_kind="half", race_seconds=4955, race_day=_day(60), vma_kmh=18.0, vma_day=_day(9)
    )
    with pg_factory() as db:
        ts_service.set_declared_level(_OTHER, stored.model_copy(update={"vma_kmh": 12.6}), db, if_match='"0"')
        ts_service.set_declared_level(_USER, stored, db, if_match='"0"')
    _build(pg_factory)

    assert [call.declared for call in recorder.calls] == [
        [],
        [
            predict.Declaration(_day(60).toordinal(), 4955.0, 21097.5 / 4955, 0.03),
            predict.Declaration(_day(9).toordinal(), 360.0, 5.0, 0.05),
        ],
    ]


@contextmanager
def _real_engine(pg_factory, history: list[Any]) -> Iterator[None]:
    """The real engine over a synthetic history moved to end yesterday, for an athlete with nothing else set."""
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        db.get_one(users_models.Users, _USER).max_heart_rate = 190
        db.commit()
    today = date.today()
    shift = today - histories.END
    runs = [dataclasses.replace(a, day=a.day + shift) for a in history]
    runs = [a for a in runs if a.day < today]
    inputs = (runs, histories.health(today), {a.activity_id: 1 for a in runs})
    with (
        patch.object(ts_service, "compute_status", _COMPUTE),
        patch.object(ts_service, "load_inputs", lambda user_id, db: inputs),
    ):
        yield


@pytest.fixture
def engine(pg_factory):
    """Steady running with a 10 km race."""
    with _real_engine(pg_factory, histories.constant(race_days_ago=100)):
        yield


def _today(suggestion: dict[str, Any]) -> dict[str, Any]:
    return next(d for d in suggestion["days"] if str(d["day"]) == date.today().isoformat())


def test_a_saved_goal_shapes_the_suggestion_the_same_day(pg_factory, engine):
    before = _status(pg_factory)["suggestion"]
    assert before["days"] and "goal" not in before

    marathon = ts_schema.Goal(day=_day(-45), kind="marathon", distance_m=42195.0, ascent_m=None, target_seconds=None)
    with pg_factory() as db:
        ts_service.set_goal(_USER, marathon, db, if_match='"0"')
    after = _status(pg_factory)["suggestion"]

    assert (after["goal"]["kind"], after["goal"]["day"], after["goal"]["phase"]) == (
        "marathon",
        _day(-45).isoformat(),
        "specific",
    )
    low, expected, high = (after["goal"][f"{bound}_seconds"] for bound in ("low", "expected", "high"))
    assert None not in (low, expected, high)
    assert low <= expected <= high


def test_a_newcomer_with_a_trail_goal_still_gets_a_status(pg_factory):
    with _real_engine(pg_factory, histories.newcomer()):
        trail = ts_schema.Goal(day=_day(-50), kind="trail", distance_m=30000.0, ascent_m=1500.0, target_seconds=None)
        with pg_factory() as db:
            ts_service.set_goal(_USER, trail, db, if_match='"0"')
        goal = _status(pg_factory)["suggestion"]["goal"]

    assert (goal["kind"], goal["day"], goal["expected_seconds"]) == ("trail", _day(-50).isoformat(), None)


def test_nothing_is_sent_to_the_watch_on_race_day(pg_factory, engine):
    assert _today(_status(pg_factory)["suggestion"])["kind"] != "race"
    with pg_factory() as db:
        ts_service.set_goal(
            _USER,
            ts_schema.Goal(day=date.today(), kind="10k", distance_m=10000.0, ascent_m=None, target_seconds=None),
            db,
            if_match='"0"',
        )

    assert _today(_status(pg_factory)["suggestion"])["kind"] == "race"
    with pg_factory() as db:
        assert ts_integration.run_of_day(_USER, date.today(), db) is None


def test_the_run_sent_to_the_watch_is_named_in_each_runner_s_language(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _OTHER)
    with pg_factory() as db:
        db.get_one(users_models.Users, _USER).preferred_language = "fr"
        db.commit()
    easy = {"day": date.today().isoformat(), "kind": "easy", "minutes": 35, "session": None, "distance_km": None}
    status = {"suggestion": {"day": date.today().isoformat(), "days": [easy]}}

    with patch.object(ts_service, "get_status", return_value=status), pg_factory() as db:
        assert ts_integration.run_of_day(_USER, date.today(), db).name == "Footing facile"
        assert ts_integration.run_of_day(_OTHER, date.today(), db).name == "Easy run"


def _held_weeks() -> list[Any]:
    """A run every day, the Monday and Tuesday of the third week before this one left out: a usual week is due."""
    today = date.today()
    shift = today - histories.END
    skipped = {suggest.monday(today) - timedelta(days=k) for k in (21, 20)}
    days = [today - timedelta(days=k) for k in range(1, 300)]
    return [histories.easy_run(d - shift, n) for n, d in enumerate(days, start=1) if d not in skipped]


def test_the_saved_state_of_mind_sets_the_raise_of_the_week_the_status_answers(pg_factory):
    weeks = {}
    with _real_engine(pg_factory, _held_weeks()):
        weeks["normal"] = _status(pg_factory)["suggestion"]["week"]
        for version, intent in enumerate(("maintain", "performance")):
            with pg_factory() as db:
                ts_service.set_intent(_USER, ts_schema.Intent(intent=intent), db, if_match=f'"{version}"')
            weeks[intent] = _status(pg_factory)["suggestion"]["week"]

    normal = weeks["normal"]["target_why"]
    assert normal["code"] == "usual" and normal["raised"] > 0
    assert {intent: week["intent"] for intent, week in weeks.items()} == {i: i for i in weeks}
    assert weeks["maintain"]["target_why"]["raised"] == 0
    assert weeks["performance"]["target_why"]["raised"] == pytest.approx(2 * normal["raised"])
    for week in weeks.values():
        why = week["target_why"]
        assert why["usual"] == normal["usual"]
        assert week["target"] == pytest.approx(why["usual"] * (1 + why["raised"]))
    assert weeks["maintain"]["target"] < weeks["normal"]["target"] < weeks["performance"]["target"]


def test_the_strength_session_sent_to_the_watch_uses_the_saved_equipment_and_the_language(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        db.get_one(users_models.Users, _USER).preferred_language = "fr"
        db.commit()
        ts_service.set_strength_settings(
            _USER,
            ts_schema.StrengthSettings(enabled=True, equipment=["bench"], day_a=None, day_b=None),
            db,
            if_match='"0"',
        )
    today = date.today().isoformat()
    lifting = {"slot": "b", "is_done": False, **strength.content("b", 8, ["bench"], "threshold", False), "day": today}
    status = {"suggestion": {"day": today, "days": [], "strength": {"sessions": [lifting]}}}

    with patch.object(ts_service, "get_status", return_value=status), pg_factory() as db:
        plan = ts_integration.strength_of_day(_USER, "b", date.today(), db)

    assert plan is not None
    assert plan.name == "Renfo B"
    assert "SINGLE_LEG_HIP_RAISE_WITH_FOOT_ON_BENCH" in [e.exercise_name for e in plan.exercises]


# Each changes a value the athlete set, leaving every count the key reads as it was.
_VALUES: dict[str, Callable[[Session, SimpleNamespace], Any]] = {
    "a race no longer marked as one": lambda db, scene: ts_service.set_race_flag(
        _USER, scene.race, ts_schema.RaceFlag(is_race=False), db, if_match='"1"'
    ),
    "a run taken back into the efforts": lambda db, scene: ts_service.set_effort_flag(
        _USER, scene.easy, ts_schema.EffortFlag(ignored=False), db, if_match='"1"'
    ),
    "a fatigue rating changed": lambda db, scene: ts_service.set_fatigue_rating(
        _USER, _day(1), ts_schema.FatigueLevel(rating=3), db, if_match='"1"'
    ),
    "a fatigue rating cleared": lambda db, scene: ts_service.set_fatigue_rating(
        _USER, _day(1), ts_schema.FatigueLevel(rating=None), db, if_match='"1"'
    ),
    "the easy heart rate changed": lambda db, scene: ts_service.set_settings(
        _USER, ts_schema.Settings(easy_hr=155), db, if_match='"1"'
    ),
    "the state of mind changed": lambda db, scene: ts_service.set_intent(
        _USER, ts_schema.Intent(intent="maintain"), db, if_match='"0"'
    ),
    "the chosen quality changed": lambda db, scene: ts_service.set_focus(
        _USER, ts_schema.Focus(quality="vo2max", weeks=2), db, if_match='"0"'
    ),
}


@pytest.mark.parametrize("change", list(_VALUES))
def test_a_changed_value_builds_the_cached_status_again_without_the_invalidation(pg_factory, scene, change):
    first = _status(pg_factory)
    assert _status(pg_factory) is first

    with patch.object(ts_service, "invalidate"), pg_factory() as db:
        _VALUES[change](db, scene)

    again = _status(pg_factory)
    assert again is not first
    assert _status(pg_factory) is again


def test_an_analysis_made_again_leaves_the_versions_in_the_key(pg_factory, scene):
    with pg_factory() as db:
        count, last, versions = ts_crud.get_analysis_stamp(_USER, db)
    assert versions == 3
    values = ts_crud.AnalysisValues(
        engine_version=analysis.ENGINE_VERSION,
        analysed_at=datetime.now(UTC),
        track_lock_id=None,
        day=_day(5),
        sport="running",
        sub_sport="trail",
        hr_source="optical",
        minutes=41.5,
        moving_seconds=2350,
        distance=8100.0,
        ascent=12.0,
        hr_score=0.91,
        speed_score=0.87,
        gap_factor=1.03,
        details={"stopped_share": 0.25},
    )

    with pg_factory() as db:
        ts_crud.save_analysis(scene.tempo, _USER, values, False, db)
        db.commit()
    with pg_factory() as db:
        again = ts_crud.get_analysis_stamp(_USER, db)

    assert again[1] != last
    assert (again[0], again[2]) == (count, versions)


def test_the_neighbour_s_inputs_leave_the_cached_status_served(pg_factory, scene):
    first = _status(pg_factory)
    with pg_factory() as db:
        db.add(sleep_models.HealthSleep(user_id=_OTHER, date=_day(1), resting_heart_rate=60, avg_overnight_hrv=30))
        db.execute(
            update(sleep_models.HealthSleep)
            .where(sleep_models.HealthSleep.user_id == _OTHER, sleep_models.HealthSleep.date == _day(0))
            .values(avg_overnight_hrv=21)
        )
        db.add(ts_models.TrainingStatusFatigue(user_id=_OTHER, date=_day(2), rating=1))
        ts_crud.save_intent(_OTHER, ts_schema.Intent(intent="performance"), '"0"', db)
        ts_crud.save_focus(_OTHER, ts_schema.Focus(quality="hills", weeks=2), suggest.monday(_day(0)), '"0"', db)
        db.execute(
            update(ts_models.TrainingStatusActivity)
            .where(ts_models.TrainingStatusActivity.activity_id == scene.theirs)
            .values(is_race=True, analysed_at=datetime.now(UTC))
        )
        db.commit()

    assert _status(pg_factory) is first


def test_a_new_activity_to_analyse_builds_the_cached_status_again(pg_factory, scene):
    first = _status(pg_factory)
    _activity(pg_factory, _USER, 0, "Not analysed yet")

    assert _status(pg_factory) is not first


def test_an_analysis_starting_builds_the_cached_status_again(pg_factory, scene):
    first = _status(pg_factory)
    ts_service._running.add(_USER)

    again = _status(pg_factory)
    assert again is not first
    assert again["analysing"] is True


def _status_during(pg_factory, name: str) -> list[dict[str, Any]]:
    """Run an analysis pass that reads the status of the athlete right after its first call to ``name``.

    The status read calls ``pending_ids`` itself; only the call made by the pass reads it.
    """
    seen: list[dict[str, Any]] = []
    hooked_once = False
    original = getattr(ts_service, name)

    def hooked(*args: Any) -> Any:
        nonlocal hooked_once
        result = original(*args)
        if not hooked_once:
            hooked_once = True
            seen.append(_status(pg_factory))
        return result

    with patch.object(ts_service, "SessionLocal", pg_factory), patch.object(ts_service, name, hooked):
        ts_service.analyse_pending(_USER)
    return seen


def test_a_pass_with_nothing_to_analyse_keeps_the_cached_status(pg_factory, scene, recorder):
    first = _status(pg_factory)

    (during,) = _status_during(pg_factory, "pending_ids")

    assert during is first
    assert _status(pg_factory) is first
    assert len(recorder.calls) == 1


def test_the_status_read_while_an_activity_is_analysed_says_so(pg_factory, scene):
    _status(pg_factory)
    _activity(pg_factory, _USER, 0, "Not analysed yet")

    (during,) = _status_during(pg_factory, "load_track")

    assert during["analysing"] is True


def _recorded_run(pg_factory, activity_id: uuid.UUID, days_ago: int) -> list[uuid.UUID]:
    """Streams of a walk, laps of a track at 4 m/s and a walk back, with the three laps stored out of order."""
    day = _day(days_ago)
    start = datetime(day.year, day.month, day.day, 8, tzinfo=UTC)
    times, lat, lon, walk = session(STANDARD, lane=3, laps=6, speed=_HOUR_SPEED)
    stamp = [(start + timedelta(seconds=float(t))).strftime("%Y-%m-%dT%H:%M:%S") for t in times]
    on_track = [walk <= t < times[-1] - walk for t in times]
    with pg_factory() as db:
        for stream_type, points in (
            (
                stream_constants.STREAM_TYPE_MAP,
                [{"lat": float(a), "lon": float(o)} for a, o in zip(lat, lon, strict=True)],
            ),
            (stream_constants.STREAM_TYPE_SPEED, [{"vel": _HOUR_SPEED if on else 1.0} for on in on_track]),
            (stream_constants.STREAM_TYPE_HR, [{"hr": 160.0 if on else 110.0} for on in on_track]),
        ):
            db.add(
                stream_models.ActivityStreams(
                    activity_id=activity_id,
                    stream_type=stream_type,
                    stream_waypoints=[{"time": s, **p} for s, p in zip(stamp, points, strict=True)],
                )
            )
        track_seconds = int(times[-1] - 2 * walk)
        bounds = [(0, int(walk)), (int(walk), track_seconds), (int(walk) + track_seconds, int(walk))]
        # Timed for less than it lasted, as with a paused watch: the speed is on the timed seconds.
        rows = [
            lap_models.ActivityLaps(
                activity_id=activity_id,
                start_time=start + timedelta(seconds=first),
                total_elapsed_time=seconds,
                total_timer_time=_TIMED_SHARE * seconds,
                total_distance=_TIMED_SHARE * seconds * (_HOUR_SPEED if lap == 1 else 1.0),
            )
            for lap, (first, seconds) in enumerate(bounds)
        ]
        db.add_all(rows[::-1])
        db.commit()
        return [row.id for row in rows]


def _stored_speeds(pg_factory, activity_id: uuid.UUID) -> dict[str, Any] | None:
    with pg_factory() as db:
        details = db.scalar(
            select(ts_models.TrainingStatusActivity.details).where(
                ts_models.TrainingStatusActivity.activity_id == activity_id
            )
        )
    return (details or {}).get("lap_speeds")


def test_lap_speeds_are_worked_out_and_kept_on_first_view(pg_factory, scene):
    lap_ids = _recorded_run(pg_factory, scene.tempo, 5)
    with pg_factory() as db:
        # laps of another run, which are not this one's
        db.add(lap_models.ActivityLaps(activity_id=scene.race, start_time=datetime.now(UTC), total_distance=400))
        db.commit()
    worked_out = ts_service.lap_flat_speeds

    with patch.object(ts_service, "lap_flat_speeds", side_effect=worked_out) as spy:
        with pg_factory() as db:
            first = ts_service.lap_labels(_USER, scene.tempo, db)
        kept = _stored_speeds(pg_factory, scene.tempo)
        with pg_factory() as db:
            second = ts_service.lap_labels(_USER, scene.tempo, db)

    assert spy.call_count == 1
    assert kept is not None and set(kept) == {str(lap_id) for lap_id in lap_ids}
    assert kept[str(lap_ids[0])] == pytest.approx(1.0, rel=0.05)
    assert kept[str(lap_ids[1])] == pytest.approx(_HOUR_SPEED, rel=0.05)
    assert first is not None
    assert first == second
    assert first["fast_pace"] == pytest.approx(1000.0 / (laps.FAST_SHARE * _HOUR_SPEED))
    assert [lap["lap_id"] for lap in first["laps"]] == lap_ids
    assert [lap["fast"] for lap in first["laps"]] == [False, True, False]
    assert first["laps"][1]["flat_pace"] == pytest.approx(1000.0 / kept[str(lap_ids[1])])
    # the rest of the analysis is kept beside the speeds
    with pg_factory() as db:
        details = db.scalar(
            select(ts_models.TrainingStatusActivity.details).where(
                ts_models.TrainingStatusActivity.activity_id == scene.tempo
            )
        )
    assert details["stopped_share"] == 0.25


def test_lap_labels_of_someone_else_s_run_are_not_given(pg_factory, scene):
    with pg_factory() as db:
        assert ts_service.lap_labels(_USER, scene.theirs, db) is None
        assert ts_service.lap_labels(_USER, uuid.uuid4(), db) is None


def test_the_activity_detail_reads_the_activity_and_its_recording(pg_factory, scene):
    _recorded_run(pg_factory, scene.tempo, 5)

    with pg_factory() as db:
        detail = ts_service.activity_detail(_USER, scene.tempo, db)
        theirs = ts_service.activity_detail(_USER, scene.theirs, db)
        unknown = ts_service.activity_detail(_USER, uuid.uuid4(), db)

    assert detail is not None
    assert (detail["activity_id"], detail["name"]) == (scene.tempo, "Tempo")
    assert detail["critical_pace"] == pytest.approx(1000.0 / _CRITICAL_SPEED)
    assert detail["bouts"], "the recording was read: its track part is run above the critical speed"
    assert detail["session"] is None, "no suggestion was kept for its day"
    assert theirs is None
    assert unknown is None


# `request_id` is set on every record by the log filter, not by the caller.
_RECORD_ATTRS = {*vars(logging.makeLogRecord({})), "message", "asctime", "request_id"}


def _logged(caplog) -> list[tuple[int, str, dict[str, str]]]:
    """Level, message template and structured fields of each record of the service."""
    return [
        (record.levelno, record.msg, {k: str(v) for k, v in vars(record).items() if k not in _RECORD_ATTRS})
        for record in caplog.records
        if record.name == ts_service.logger.name
    ]


def test_a_pause_started_and_ended_is_committed_and_logged_by_its_id_alone(pg_factory, caplog):
    ensure_user(pg_factory, _USER)
    with caplog.at_level(logging.DEBUG, logger=ts_service.logger.name):
        with pg_factory() as db:
            pause = ts_service.start_pause(_USER, db)
        with pg_factory() as db:
            assert [p.id for p in ts_crud.get_pauses(_USER, db)] == [pause.id]
        with pg_factory() as db:
            ts_service.end_pause(_USER, pause.id, db)
        with pg_factory() as db:
            assert ts_crud.get_pauses(_USER, db) == []

    ids = {"user_id": str(_USER), "pause_id": str(pause.id)}
    assert [(level, fields) for level, _, fields in _logged(caplog)] == [(logging.INFO, ids), (logging.INFO, ids)]
    assert all("%" not in message for _, message, _ in _logged(caplog))


def test_lap_speeds_kept_on_first_view_are_logged_by_ids_alone(pg_factory, scene, caplog):
    _recorded_run(pg_factory, scene.tempo, 5)
    with caplog.at_level(logging.DEBUG, logger=ts_service.logger.name):
        with pg_factory() as db:
            ts_service.lap_labels(_USER, scene.tempo, db)
        with pg_factory() as db:
            ts_service.lap_labels(_USER, scene.tempo, db)

    ((level, message, fields),) = _logged(caplog)
    assert (level, fields) == (logging.DEBUG, {"user_id": str(_USER), "activity_id": str(scene.tempo)})
    assert "%" not in message
