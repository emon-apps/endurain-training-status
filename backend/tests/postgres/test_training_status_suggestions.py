"""Stored suggestions of the training status against real PostgreSQL.

The status is built by the real engine from a synthetic history, so that a run, a ride or a pause recorded today
changes the suggestion the way the page shows it.
"""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from sqlalchemy import func, select, text

import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.health.health_sleep.models as sleep_models
import modules.training_status.crud as ts_crud
import modules.training_status.models as ts_models
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
import modules.users.users.models as users_models
from modules.training_status import analysis, status, suggest
from tests._helpers.db import ensure_user
from tests.training_status import helpers, histories

_USER = uuid.UUID(int=61)
_NEIGHBOUR = uuid.UUID(int=62)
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
_ACTIVITY_TYPES = {"running": 1, "cycling": 4}


@pytest.fixture(autouse=True)
def _isolated_status():
    with patch.object(ts_service, "fit_index", lambda: {}):
        yield
    for state in (ts_service._cache, ts_service._summaries, ts_service._context, ts_service._building):
        state.clear()
    ts_service._running.clear()
    ts_service._passing.clear()


@pytest.fixture
def clock() -> Iterator[Callable[[int], None]]:
    """Moves the service's clock by a number of days from the real one."""
    shift = [timedelta(0)]

    class Clock(date):
        @classmethod
        def today(cls) -> date:
            return date.today() + shift[0]

    def move(days: int) -> None:
        shift[0] = timedelta(days=days)

    with patch.object(ts_service, "date", Clock):
        yield move


def _day(days_ago: int) -> date:
    return date.today() - timedelta(days=days_ago)


def _create_activity(pg_factory, user_id: uuid.UUID, day: date, sport: str = "running") -> uuid.UUID:
    start = datetime(day.year, day.month, day.day, 8, tzinfo=UTC)
    with pg_factory() as db:
        activity = activity_crud.create_activity(
            activity_contracts.ActivityCore(
                user_id=user_id,
                name="Session",
                distance=8000,
                activity_type=_ACTIVITY_TYPES[sport],
                start_time=start.isoformat(),
                end_time=(start + timedelta(minutes=50)).isoformat(),
                timezone="UTC",
                total_elapsed_time=3000.0,
                total_timer_time=3000.0,
                visibility=0,
                **{flag: False for flag in _PRIVACY_FLAGS},
            ),
            db,
        )
        db.commit()
        assert activity.id is not None
        return activity.id


def _keys(values: dict[int, float]) -> dict[str, float]:
    return {str(k): v for k, v in values.items()}


def _record_activity(pg_factory, user_id: uuid.UUID, engine: status.Activity) -> uuid.UUID:
    """An activity and its up to date analysis, carrying what the engine's synthetic activity carries."""
    activity_id = _create_activity(pg_factory, user_id, engine.day, engine.sport)
    with pg_factory() as db:
        db.add(
            ts_models.TrainingStatusActivity(
                activity_id=activity_id,
                user_id=user_id,
                engine_version=analysis.ENGINE_VERSION,
                analysed_at=datetime.now(UTC) - timedelta(hours=1),
                day=engine.day,
                sport=engine.sport,
                sub_sport=engine.sub_sport,
                hr_source=engine.hr_source,
                minutes=engine.minutes,
                moving_seconds=engine.moving_seconds,
                distance=engine.distance,
                ascent=engine.ascent,
                hr_score=engine.hr_score,
                speed_score=engine.speed_score,
                gap_factor=engine.gap_factor,
                is_race=engine.is_race,
                details={
                    "stopped_share": engine.stopped_share,
                    "hr_seconds": _keys(engine.hr_seconds),
                    "efforts": _keys(engine.efforts),
                    "effort_hr": _keys(engine.effort_hr),
                },
            )
        )
        db.commit()
    return activity_id


@pytest.fixture
def scene(pg_factory) -> None:
    """Two months of a run every other day up to the day before yesterday, and the nights before today."""
    _athlete(pg_factory, histories.training(_day(60), _day(2)))


@pytest.fixture
def jogger(pg_factory) -> None:
    """The same days run as easy runs only: no effort places the level."""
    _athlete(pg_factory, [histories.easy_run(_day(k), k) for k in range(60, 1, -2)])


def _athlete(pg_factory, runs: list[status.Activity]) -> None:
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        user = db.get_one(users_models.Users, _USER)
        user.max_heart_rate, user.birthdate, user.gender = 190, date(1985, 3, 2), "male"
        db.commit()
    for engine in runs:
        _record_activity(pg_factory, _USER, engine)
    with pg_factory() as db:
        for night in helpers.nights(60, today=_day(1)):
            db.add(
                sleep_models.HealthSleep(
                    user_id=_USER,
                    date=night.day,
                    total_sleep_seconds=int(night.sleep_seconds),
                    resting_heart_rate=int(night.resting_hr),
                    avg_overnight_hrv=int(night.hrv),
                )
            )
        db.commit()


def _record(pg_factory) -> None:
    with pg_factory() as db:
        ts_service.record_suggestion(_USER, db)


def _status(pg_factory) -> dict[str, Any]:
    with pg_factory() as db:
        return ts_service.get_status(_USER, db)


def _sent(training_status: dict[str, Any]) -> dict[str, Any]:
    """The suggestion as ``GET /training_status`` sends it."""
    sent = ts_schema.TrainingStatus.model_validate(training_status).model_dump(
        mode="json", by_alias=True, exclude_unset=True
    )
    return sent["suggestion"]


def _rows(pg_factory, user_id: uuid.UUID = _USER) -> dict[date, dict[str, Any]]:
    with pg_factory() as db:
        rows = db.execute(
            select(ts_models.TrainingStatusSuggestion).where(ts_models.TrainingStatusSuggestion.user_id == user_id)
        ).scalars()
        return {row.day: row.suggestion for row in rows}


def _move_long_to_today(pg_factory) -> None:
    with pg_factory() as db:
        ts_crud.replace_move(_USER, suggest.monday(date.today()), "long", date.today(), db)
        db.commit()


def test_deleting_the_user_deletes_their_suggestions(pg_factory):
    ensure_user(pg_factory, _USER)
    with pg_factory() as db:
        db.add(
            ts_models.TrainingStatusSuggestion(
                user_id=_USER, day=date(2026, 11, 30), suggestion={"kind": "easy", "minutes": 40}
            )
        )
        db.commit()

    count = select(func.count()).select_from(ts_models.TrainingStatusSuggestion)
    with pg_factory() as db:
        assert db.scalar(count) == 1
        db.execute(text("DELETE FROM users WHERE id = :u"), {"u": _USER})
        db.commit()

    with pg_factory() as db:
        assert db.scalar(count) == 0


def test_the_kept_suggestions_of_a_week_are_the_user_s_own_and_of_those_days_only(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _NEIGHBOUR)
    monday = date(2026, 11, 23)
    with pg_factory() as db:
        for user_id, day in (
            (_USER, monday - timedelta(days=1)),
            (_USER, monday),
            (_USER, monday + timedelta(days=6)),
            (_USER, monday + timedelta(days=7)),
            (_NEIGHBOUR, monday + timedelta(days=2)),
        ):
            db.add(ts_models.TrainingStatusSuggestion(user_id=user_id, day=day, suggestion={"day": day.isoformat()}))
        db.commit()

    with pg_factory() as db:
        kept = ts_crud.get_suggestions(_USER, monday, monday + timedelta(days=6), db)

    assert kept == {
        monday: {"day": monday.isoformat()},
        monday + timedelta(days=6): {"day": (monday + timedelta(days=6)).isoformat()},
    }


def test_last_week_is_read_from_a_status_the_route_builds_itself(pg_factory, scene):
    last_monday = suggest.monday(date.today()) - timedelta(days=7)
    # the scene runs on even days ago: a ride alone on an odd one
    ride_day = next(d for d in (last_monday + timedelta(days=i) for i in range(7)) if (date.today() - d).days % 2)
    _record_activity(pg_factory, _USER, helpers.activity(ride_day, 1, minutes=60.0, sport="cycling", sub_sport="road"))
    with pg_factory() as db:
        ts_crud.save_suggestion(_USER, last_monday, _sent(_status(pg_factory)), db)
        db.commit()
    for state in (ts_service._cache, ts_service._summaries, ts_service._context):
        state.clear()

    with pg_factory() as db:
        week = ts_service.read_past_week(_USER, last_monday, db)

    assert week.days[0].planned is not None
    assert all(day.planned is None for day in week.days[1:])
    assert sum(day.done.minutes for day in week.days) > 0
    assert week.previous_start_date == last_monday - timedelta(days=7)
    # the week counts running only: a ride alone carries no load, minutes nor kilometres
    ride = week.days[(ride_day - last_monday).days].done
    assert (ride.load, ride.minutes, ride.km) == (0, 0, 0.0)


def test_a_suggestion_without_a_level_is_kept_and_read_back_as_a_past_week(pg_factory, jogger):
    _record(pg_factory)
    row = _rows(pg_factory)[date.today()]
    assert row["paces"]["threshold"] is None
    assert all(d["kind"] != "quality" for d in row["days"])

    last_monday = suggest.monday(date.today()) - timedelta(days=7)
    with pg_factory() as db:
        ts_crud.save_suggestion(_USER, last_monday, row, db)
        db.commit()
    with pg_factory() as db:
        week = ts_service.read_past_week(_USER, last_monday, db)
    assert week.days[0].planned is not None


def test_two_passes_on_one_day_keep_one_row_as_the_route_sends_it(pg_factory, scene):
    _record(pg_factory)
    _record(pg_factory)

    assert _rows(pg_factory) == {date.today(): _sent(_status(pg_factory))}


def test_the_row_follows_a_suggestion_that_changes_during_the_day(pg_factory, scene):
    _record(pg_factory)
    first = _status(pg_factory)
    _move_long_to_today(pg_factory)
    _record(pg_factory)

    moved = _status(pg_factory)
    assert _sent(moved) != _sent(first)
    assert _rows(pg_factory) == {date.today(): _sent(moved)}


def test_the_row_no_longer_moves_once_a_run_is_recorded_that_day(pg_factory, scene):
    _record(pg_factory)
    before = _sent(_status(pg_factory))
    _record_activity(pg_factory, _USER, histories.easy_run(date.today(), 1))

    ran = _status(pg_factory)
    assert ran["suggestion"]["days"][0]["is_done"] is True
    _record(pg_factory)
    _move_long_to_today(pg_factory)
    _record(pg_factory)

    assert _sent(_status(pg_factory)) != before
    assert _rows(pg_factory) == {date.today(): before}


def test_a_ride_alone_that_day_leaves_the_row_following_the_suggestion(pg_factory, scene):
    _record(pg_factory)
    _record_activity(
        pg_factory, _USER, helpers.activity(date.today(), 1, minutes=60.0, sport="cycling", sub_sport="road")
    )

    rode = _status(pg_factory)
    assert rode["suggestion"]["done_today"] is not None
    assert rode["suggestion"]["days"][0]["is_done"] is False
    _record(pg_factory)
    _move_long_to_today(pg_factory)
    _record(pg_factory)

    assert _rows(pg_factory) == {date.today(): _sent(_status(pg_factory))}


def _nothing_analysed(pg_factory) -> None:
    ensure_user(pg_factory, _USER)
    _create_activity(pg_factory, _USER, _day(3))


def _analyses_pending(pg_factory) -> None:
    for days_ago in (3, 5, 7):
        _create_activity(pg_factory, _USER, _day(days_ago))


@pytest.mark.parametrize("make", [_nothing_analysed, _analyses_pending], ids=["nothing analysed", "analyses pending"])
def test_a_status_without_a_suggestion_records_nothing(pg_factory, request, make):
    if make is _analyses_pending:
        request.getfixturevalue("scene")
    make(pg_factory)

    assert "suggestion" not in _status(pg_factory)
    _record(pg_factory)

    assert _rows(pg_factory) == {}


def test_a_declared_pause_is_recorded_as_paused_days(pg_factory, scene):
    with pg_factory() as db:
        ts_crud.create_pause(_USER, date.today(), db)
        db.commit()

    _record(pg_factory)

    (row,) = _rows(pg_factory).values()
    assert row["days"]
    assert {day["kind"] for day in row["days"]} == {"pause"}


def test_a_pass_across_midnight_keeps_the_suggestion_on_its_own_day(pg_factory, scene, clock):
    built = ts_service.get_status
    seen: list[dict[str, Any]] = []

    def across_midnight(user_id: uuid.UUID, db) -> dict[str, Any]:
        training_status = built(user_id, db)
        seen.append(training_status)
        clock(0)
        return training_status

    clock(-1)
    with patch.object(ts_service, "get_status", across_midnight):
        _record(pg_factory)
    (yesterday,) = seen
    assert yesterday["suggestion"]["day"] == _day(1).isoformat()
    _record(pg_factory)

    assert _rows(pg_factory) == {_day(1): _sent(yesterday), date.today(): _sent(_status(pg_factory))}


def _recorded_week(day: date, roles: dict[date, str]) -> dict[str, Any]:
    """A row as the scheduled pass keeps it: the days from `day` to Sunday, a session or a long run where given."""
    template = json.loads(_RECORDED)
    easy, upkeep, main = template["days"][0], template["days"][1], template["days"][4]
    long_run = {
        **easy,
        "kind": "long",
        "minutes": 80,
        "distance_km": 15.0,
        "km": 15.0,
        "reasons": [{"code": "long_basis", "recent_km": 15.0, "cap_km": 18.0}],
    }
    shapes = {"main": main, "upkeep": upkeep, "long": long_run}
    days = [day + timedelta(days=i) for i in range(7 - day.weekday())]
    template["day"] = day.isoformat()
    template["week"]["start"] = suggest.monday(day).isoformat()
    template["days"] = [{**shapes.get(roles.get(d, ""), easy), "day": d.isoformat()} for d in days]
    shown = ts_schema.Suggestion.model_validate(template)
    return shown.model_dump(mode="json", by_alias=True, exclude_unset=True)


def test_the_roles_recorded_on_the_past_days_of_the_week_reach_the_plan(pg_factory, scene, clock):
    back = (date.today().weekday() - 3) % 7
    clock(-back)
    thursday = date.today() - timedelta(days=back)
    monday = suggest.monday(thursday)
    friday, sunday = monday + timedelta(days=4), monday + timedelta(days=6)
    recorded = {
        monday - timedelta(days=1): {monday - timedelta(days=1): "main"},  # the week before
        monday: {monday: "upkeep", friday: "main", sunday: "long"},
        monday + timedelta(days=1): {monday + timedelta(days=1): "long", friday: "main"},
        monday + timedelta(days=2): {friday: "main"},
        thursday: {thursday: "main", sunday: "long"},  # today's, not run yet
    }
    with pg_factory() as db:
        for day, roles in recorded.items():
            ts_crud.save_suggestion(_USER, day, _recorded_week(day, roles), db)
        db.commit()
    plan = suggest.plan
    seen: list[dict[date, str]] = []

    def spy(view: suggest.View):
        seen.append(view.recorded_roles)
        return plan(view)

    with patch.object(suggest, "plan", spy):
        _status(pg_factory)

    assert seen[0] == {monday: "upkeep", monday + timedelta(days=1): "long"}


def test_the_roles_recorded_for_another_athlete_do_not_reach_the_plan(pg_factory, scene, clock):
    ensure_user(pg_factory, _NEIGHBOUR)
    back = (date.today().weekday() - 3) % 7
    clock(-back)
    monday = suggest.monday(date.today() - timedelta(days=back))
    tuesday = monday + timedelta(days=1)
    with pg_factory() as db:
        ts_crud.save_suggestion(_NEIGHBOUR, monday, _recorded_week(monday, {monday: "upkeep"}), db)
        ts_crud.save_suggestion(_USER, tuesday, _recorded_week(tuesday, {tuesday: "long"}), db)
        db.commit()
    plan = suggest.plan
    seen: list[dict[date, str]] = []

    def spy(view: suggest.View):
        seen.append(view.recorded_roles)
        return plan(view)

    with patch.object(suggest, "plan", spy):
        _status(pg_factory)

    assert seen[0] == {tuesday: "long"}


def _goal_main_row(day: date, phase: str) -> dict[str, Any]:
    """A row whose first day is a goal's main session at marathon pace, of `phase`, proposed for fifty minutes."""
    row = _recorded_week(day, {day: "main"})
    first = row["days"][0]
    first["session"] = {**first["session"], "type": "pace_marathon", "seconds": 3000}
    first["reasons"] = [{"code": "goal_main", "phase": phase}]
    shown = ts_schema.Suggestion.model_validate(row)
    return shown.model_dump(mode="json", by_alias=True, exclude_unset=True)


def _marathon_in_its_third_specific_week(pg_factory, clock) -> tuple[date, list[date]]:
    """Today a Monday, a marathon whose specific weeks began two weeks ago; a run day of each of those weeks."""
    back = date.today().weekday()
    ran = [date.today() - timedelta(days=2 * k) for k in range(1, 31)]  # the scene's runs
    clock(-back)
    monday = date.today() - timedelta(days=back)
    # eight specific weeks, then a taper of 19 days starting in the week its first day falls in
    race = monday + timedelta(weeks=6, days=20)
    with pg_factory() as db:
        ts_crud.save_goal(
            _USER,
            ts_schema.Goal(day=race, kind="marathon", distance_m=42195.0, ascent_m=None, target_seconds=None),
            '"0"',
            db,
        )
        db.commit()
    weeks = [monday - timedelta(weeks=w) for w in (2, 1)]
    return monday, [min(d for d in ran if start <= d < start + timedelta(days=7)) for start in weeks]


def _main_session(suggestion: dict[str, Any]) -> dict[str, Any]:
    return next(d["session"] for d in suggestion["days"] if any(r["code"] == "goal_main" for r in d["reasons"] or []))


def test_the_goal_main_sessions_recorded_and_run_move_the_race_pace_sessions_on(pg_factory, scene, clock):
    _, recorded = _marathon_in_its_third_specific_week(pg_factory, clock)
    with pg_factory() as db:
        for day in recorded:
            ts_crud.save_suggestion(_USER, day, _goal_main_row(day, "specific"), db)
        db.commit()

    plan = suggest.plan
    seen: list[suggest.View] = []

    def spy(view: suggest.View):
        seen.append(view)
        return plan(view)

    with patch.object(suggest, "plan", spy):
        suggestion = _status(pg_factory)["suggestion"]

    assert seen[0].recorded_goal_mains == dict.fromkeys(recorded, ("pace_marathon", 3000.0))
    assert seen[0].recorded_roles == {}, "the roles are this week's alone"
    assert suggestion["goal"]["phase"] == "specific"
    third = suggest.SPECIFIC_SESSIONS["marathon"][2]
    main = _main_session(suggestion)
    assert (main["type"], main["reps"], main["rep_seconds"]) == (third.type, third.reps, third.seconds)


def test_a_goal_main_session_recorded_in_a_taper_is_no_step(pg_factory, scene, clock):
    _, recorded = _marathon_in_its_third_specific_week(pg_factory, clock)
    with pg_factory() as db:
        for day in recorded:
            ts_crud.save_suggestion(_USER, day, _goal_main_row(day, "taper"), db)
        db.commit()

    main = _main_session(_status(pg_factory)["suggestion"])

    first = suggest.SPECIFIC_SESSIONS["marathon"][0]
    assert (main["type"], main["reps"], main["rep_seconds"]) == (first.type, first.reps, first.seconds)


@pytest.fixture
def firsts() -> Iterator[list[date]]:
    """The first day of each read of the recorded suggestions."""
    read = ts_crud.get_suggested_days
    seen: list[date] = []

    def spy(user_id: uuid.UUID, first: date, last: date, db: Any) -> dict[date, dict[str, Any]]:
        seen.append(first)
        return read(user_id, first, last, db)

    with patch.object(ts_crud, "get_suggested_days", spy):
        yield seen


def test_the_suggestions_before_this_week_are_read_only_with_a_goal(pg_factory, scene, clock, firsts):
    _status(pg_factory)
    ts_service.invalidate(_USER)
    monday, _ = _marathon_in_its_third_specific_week(pg_factory, clock)
    _status(pg_factory)

    assert firsts[0] == monday
    assert firsts[1] == monday - timedelta(days=suggest.RECORDED_GOAL_DAYS)


def test_after_the_race_the_suggestions_are_read_from_the_race(pg_factory, scene, clock, firsts):
    monday, _ = _marathon_in_its_third_specific_week(pg_factory, clock)
    race = monday + timedelta(weeks=6, days=20)
    clock((race + timedelta(days=40) - date.today()).days)
    _status(pg_factory)

    assert firsts == [race - timedelta(days=suggest.RECORDED_GOAL_DAYS)]


def test_the_kept_weeks_read_what_each_suggestion_said_of_its_week_and_race(pg_factory):
    ensure_user(pg_factory, _USER)
    ensure_user(pg_factory, _NEIGHBOUR)
    monday = date(2026, 11, 30)
    race = monday + timedelta(days=13)
    row = _goal_main_row(monday, "specific")
    row["goal"] = {"day": race.isoformat(), "phase": "specific"}
    paused = {"day": monday.isoformat(), "week": {"start": monday.isoformat()}, "days": [{"kind": "pause"}]}
    with pg_factory() as db:
        ts_crud.save_suggestion(_USER, monday, row, db)
        ts_crud.save_suggestion(_USER, monday + timedelta(days=1), paused, db)
        ts_crud.save_suggestion(_USER, monday + timedelta(days=2), row, db)
        ts_crud.save_suggestion(_NEIGHBOUR, monday, row, db)
        db.commit()

    with pg_factory() as db:
        kept = ts_crud.get_kept_weeks(_USER, monday, monday + timedelta(days=1), db)

    week = row["week"]
    assert kept == {
        monday: {
            "kind": "quality",
            "block": week["block"],
            "block_week": week["block_week"],
            "projected": week["projected"],
            "projected_km": week["projected_km"],
            "phase": "specific",
            "race_day": race,
        },
        monday + timedelta(days=1): {
            "kind": "pause",
            "block": None,
            "block_week": None,
            "projected": None,
            "projected_km": None,
            "phase": None,
            "race_day": None,
        },
    }


def test_a_past_week_of_the_planning_is_planned_as_its_monday_kept_it(pg_factory, scene, clock):
    back = date.today().weekday()
    clock(-back)
    last = date.today() - timedelta(days=back, weeks=1)
    with pg_factory() as db:
        for day, load, km in ((last, 400.0, 60.0), (last + timedelta(days=3), 250.0, 40.0)):
            row = _recorded_week(day, {})
            row["week"].update(projected=load, projected_km=km)
            ts_crud.save_suggestion(_USER, day, row, db)
        db.commit()

    training_status = _status(pg_factory)

    assert "planning" not in training_status["suggestion"]
    week = next(w for w in training_status["planning"]["weeks"] if w["start_date"] == last.isoformat())
    assert (week["planned_km"], week["planned_load"]) == (60.0, 400.0)


def test_the_pass_records_each_athlete_with_activities(pg_factory, scene):
    ensure_user(pg_factory, _NEIGHBOUR)

    with patch.object(ts_service, "SessionLocal", pg_factory):
        ts_service.record_suggestions()

    assert set(_rows(pg_factory)) == {date.today()}
    assert _rows(pg_factory, _NEIGHBOUR) == {}


# The suggestion of the scene above on 2026-11-30, in the route's form that a recorded row equals. Rows are
# read again months after they were written: renaming or removing a `code` or a `kind` of a `Literal` of the
# schema makes the old rows unreadable, so it comes with the migration of those rows.
_RECORDED = """
{
  "day": "2026-11-30",
  "signals": [],
  "held": [],
  "week": {
    "start": "2026-11-30",
    "done_days": [],
    "target": 278.975,
    "target_why": {
      "code": "usual",
      "usual": 274.25,
      "raised": 0.01722880583409298
    },
    "block": "hills",
    "block_week": 1,
    "done": 0.0,
    "projected": 444.45000000000005,
    "projected_km": 56.016000000000005,
    "long_km": 11.927147862428189,
    "mode": "normal"
  },
  "days": [
    {
      "day": "2026-11-30",
      "is_done": false,
      "kind": "easy",
      "minutes": 38,
      "load": 54,
      "optional": false,
      "session": null,
      "distance_km": null,
      "km": 7.2,
      "reasons": []
    },
    {
      "day": "2026-12-01",
      "is_done": false,
      "kind": "quality",
      "minutes": 50,
      "load": 80,
      "optional": false,
      "session": {
        "type": "threshold",
        "main": false,
        "reps": 2,
        "rep_seconds": 600,
        "recovery_seconds": 120,
        "pace_slow": 257.73195876288656,
        "pace_fast": 257.73195876288656,
        "warmup_seconds": 1080,
        "cooldown_seconds": 600,
        "seconds": 3000
      },
      "distance_km": null,
      "km": 10.4,
      "reasons": [
        {
          "code": "block_upkeep",
          "block": "hills"
        }
      ]
    },
    {
      "day": "2026-12-02",
      "is_done": false,
      "kind": "easy",
      "minutes": 38,
      "load": 54,
      "optional": false,
      "session": null,
      "distance_km": null,
      "km": 7.2,
      "reasons": [
        {
          "code": "after_session"
        }
      ]
    },
    {
      "day": "2026-12-03",
      "is_done": false,
      "kind": "easy",
      "minutes": 38,
      "load": 54,
      "optional": false,
      "session": null,
      "distance_km": null,
      "km": 7.2,
      "reasons": []
    },
    {
      "day": "2026-12-04",
      "is_done": false,
      "kind": "quality",
      "minutes": 50,
      "load": 94,
      "optional": false,
      "session": {
        "type": "hills",
        "main": true,
        "reps": 8,
        "rep_seconds": 40,
        "recovery_seconds": 40,
        "pace_slow": null,
        "pace_fast": null,
        "warmup_seconds": 1800,
        "cooldown_seconds": 600,
        "seconds": 3000
      },
      "distance_km": null,
      "km": 9.6,
      "reasons": [
        {
          "code": "block_main",
          "block": "hills"
        }
      ]
    },
    {
      "day": "2026-12-05",
      "is_done": false,
      "kind": "easy",
      "minutes": 38,
      "load": 54,
      "optional": false,
      "session": null,
      "distance_km": null,
      "km": 7.2,
      "reasons": [
        {
          "code": "after_session"
        }
      ]
    },
    {
      "day": "2026-12-06",
      "is_done": false,
      "kind": "easy",
      "minutes": 38,
      "load": 54,
      "optional": false,
      "session": null,
      "distance_km": null,
      "km": 7.2,
      "reasons": []
    }
  ],
  "strength": {
    "sessions": []
  },
  "done_today": null,
  "paces": {
    "threshold": 257.73195876288656,
    "vo2max_slow": 222.8767784808207,
    "vo2max_fast": 221.22968681703622,
    "easy": 312.5
  },
  "moves": []
}
"""


def test_a_recorded_row_stays_readable_by_the_schema():
    recorded = json.loads(_RECORDED)

    shown = ts_schema.Suggestion.model_validate(recorded)

    assert shown.model_dump(mode="json", by_alias=True, exclude_unset=True) == recorded


def test_a_goal_recorded_before_its_pace_and_splits_stays_readable_by_the_schema():
    recorded = json.loads(_RECORDED)
    recorded["goal"] = {
        "kind": "half",
        "day": "2027-03-07",
        "days_left": 20,
        "phase": "specific",
        "expected_seconds": 5300.0,
        "low_seconds": 5170.0,
        "high_seconds": 5450.0,
        "target_seconds": None,
        "specific_weeks": 8,
        "specific_weeks_left": 3,
    }

    shown = ts_schema.Suggestion.model_validate(recorded)

    assert shown.goal is not None and shown.goal.pace is None and shown.goal.passages == []
    assert shown.model_dump(mode="json", by_alias=True, exclude_unset=True) == recorded
