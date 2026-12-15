"""Persistence of the training status: analyses, pauses, the week plan, fatigue ratings, settings and run flags."""

import uuid
from collections.abc import Collection
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any, get_args

from sqlalchemy import and_, delete, func, not_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import core.database as core_database
import core.etag as core_etag
import core.exceptions as core_exceptions
import modules.training_status.models as ts_models
import modules.training_status.schema as ts_schema
from modules.training_status import suggest


def _read(row: ts_models.TrainingStatusPause) -> ts_schema.Pause:
    return ts_schema.Pause(id=row.id, first_day=row.first_day, last_day=row.last_day)


def get_pauses(user_id: uuid.UUID, db: Session) -> list[ts_schema.Pause]:
    """Return every pause of a user.

    Args:
        user_id: The pauses' owner.
        db: Database session.

    Returns:
        The pauses, oldest first.
    """
    rows = db.execute(
        select(ts_models.TrainingStatusPause)
        .where(ts_models.TrainingStatusPause.user_id == user_id)
        .order_by(ts_models.TrainingStatusPause.first_day)
    ).scalars()
    return [_read(row) for row in rows]


def get_run_days_after(user_id: uuid.UUID, day: date, db: Session) -> set[date]:
    """Return the days after a date with a run long enough to count, from the analysed activities.

    Args:
        user_id: The runner.
        day: The runs of this day and before are left out.
        db: Database session.

    Returns:
        The days with a run.
    """
    rows = db.execute(
        select(ts_models.TrainingStatusActivity.day).where(
            ts_models.TrainingStatusActivity.user_id == user_id,
            ts_models.TrainingStatusActivity.sport == "running",
            ts_models.TrainingStatusActivity.minutes >= suggest.RUN_MINUTES,
            ts_models.TrainingStatusActivity.day > day,
        )
    ).scalars()
    return set(rows)


def create_pause(user_id: uuid.UUID, first_day: date, db: Session) -> ts_schema.Pause:
    """Stage a new pause that lasts until ended.

    Args:
        user_id: The pause's owner.
        first_day: Day the pause starts.
        db: Database session.

    Returns:
        The pause.
    """
    row = ts_models.TrainingStatusPause(user_id=user_id, first_day=first_day)
    db.add(row)
    db.flush()
    return _read(row)


def end_pause(user_id: uuid.UUID, pause_id: uuid.UUID, last_day: date | None, db: Session) -> None:
    """Stage the end of a pause, or its removal when it would hold no day.

    Args:
        user_id: The pause's owner.
        pause_id: The pause.
        last_day: Its last day; None or a day before the first one removes it.
        db: Database session.
    """
    row = db.execute(
        select(ts_models.TrainingStatusPause).where(
            ts_models.TrainingStatusPause.id == pause_id, ts_models.TrainingStatusPause.user_id == user_id
        )
    ).scalar_one()
    if last_day is None or last_day < row.first_day:
        db.delete(row)
    else:
        row.last_day = last_day
    db.flush()


def _session_days_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusSessionDays | None:
    return db.execute(
        select(ts_models.TrainingStatusSessionDays).where(ts_models.TrainingStatusSessionDays.user_id == user_id)
    ).scalar_one_or_none()


def _session_days_read(row: ts_models.TrainingStatusSessionDays | None) -> ts_schema.SessionDaysRead:
    if row is None:
        return ts_schema.SessionDaysRead(vo2max=None, threshold=None, hills=None, runs_per_week=None, version=0)
    return ts_schema.SessionDaysRead(
        vo2max=row.vo2max_day,
        threshold=row.threshold_day,
        hills=row.hills_day,
        runs_per_week=row.runs_per_week,
        version=row.version,
    )


def get_session_days(user_id: uuid.UUID, db: Session) -> ts_schema.SessionDaysRead:
    """Return the preferred session days of a user, all empty at version 0 until first saved.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The preferred days.
    """
    return _session_days_read(_session_days_row(user_id, db))


def save_session_days(
    user_id: uuid.UUID, days: ts_schema.SessionDays, if_match: str, db: Session
) -> ts_schema.SessionDaysRead:
    """Stage the preferred session days, replacing the ones the client read.

    Args:
        user_id: The athlete.
        days: The new preferred days.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved days.

    Raises:
        PreconditionFailedError: The days changed since the client read them.
    """
    row = _session_days_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "preferred session days")
    if row is None:
        row = ts_models.TrainingStatusSessionDays(user_id=user_id)
        db.add(row)
    row.vo2max_day, row.threshold_day, row.hills_day = days.vo2max, days.threshold, days.hills
    row.runs_per_week = days.runs_per_week
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The preferred session days were modified by someone else; re-read them and retry"
        ) from err
    return _session_days_read(row)


def _strength_settings_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusStrengthSettings | None:
    return db.execute(
        select(ts_models.TrainingStatusStrengthSettings).where(
            ts_models.TrainingStatusStrengthSettings.user_id == user_id
        )
    ).scalar_one_or_none()


def _strength_settings_read(row: ts_models.TrainingStatusStrengthSettings | None) -> ts_schema.StrengthSettingsRead:
    if row is None:
        return ts_schema.StrengthSettingsRead(enabled=True, equipment=[], day_a=None, day_b=None, version=0)
    # A row may still hold a code no longer offered (the band): it is dropped here rather than rewritten, and a
    # write that sends it back is refused by `EquipmentItem`.
    offered = get_args(ts_schema.EquipmentItem)
    return ts_schema.StrengthSettingsRead.model_validate(
        {
            "enabled": row.enabled,
            "equipment": [code for code in row.equipment if code in offered],
            "day_a": row.day_a,
            "day_b": row.day_b,
            "version": row.version,
        }
    )


def get_strength_settings(user_id: uuid.UUID, db: Session) -> ts_schema.StrengthSettingsRead:
    """Return the strength settings of a user, switched on with no equipment and no day at version 0 until first saved.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The strength settings.
    """
    return _strength_settings_read(_strength_settings_row(user_id, db))


def save_strength_settings(
    user_id: uuid.UUID, settings: ts_schema.StrengthSettings, if_match: str, db: Session
) -> ts_schema.StrengthSettingsRead:
    """Stage the strength settings, replacing the ones the client read.

    Args:
        user_id: The athlete.
        settings: The new strength settings.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved settings.

    Raises:
        PreconditionFailedError: The settings changed since the client read them.
    """
    row = _strength_settings_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "strength settings")
    if row is None:
        row = ts_models.TrainingStatusStrengthSettings(user_id=user_id)
        db.add(row)
    row.enabled = settings.enabled
    row.equipment, row.day_a, row.day_b = list[str](settings.equipment), settings.day_a, settings.day_b
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The strength settings were modified by someone else; re-read them and retry"
        ) from err
    return _strength_settings_read(row)


def _goal_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusGoal | None:
    return db.execute(
        select(ts_models.TrainingStatusGoal).where(ts_models.TrainingStatusGoal.user_id == user_id)
    ).scalar_one_or_none()


def _goal_read(row: ts_models.TrainingStatusGoal | None) -> ts_schema.GoalRead:
    if row is None:
        return ts_schema.GoalRead(day=None, kind=None, distance_m=None, ascent_m=None, target_seconds=None, version=0)
    return ts_schema.GoalRead.model_validate(row, from_attributes=True)


def get_goal(user_id: uuid.UUID, db: Session) -> ts_schema.GoalRead:
    """Return the goal race of a user, all empty at version 0 until first saved.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The goal.
    """
    return _goal_read(_goal_row(user_id, db))


def save_goal(user_id: uuid.UUID, goal: ts_schema.Goal, if_match: str, db: Session) -> ts_schema.GoalRead:
    """Stage the goal race, replacing the one the client read; every field null removes it.

    Args:
        user_id: The athlete.
        goal: The new goal.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved goal.

    Raises:
        PreconditionFailedError: The goal changed since the client read it.
    """
    row = _goal_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "goal race")
    if row is None:
        row = ts_models.TrainingStatusGoal(user_id=user_id)
        db.add(row)
    row.day, row.kind, row.distance_m, row.ascent_m = goal.day, goal.kind, goal.distance_m, goal.ascent_m
    row.target_seconds = goal.target_seconds
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The goal race was modified by someone else; re-read it and retry"
        ) from err
    return _goal_read(row)


def _declared_level_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusDeclaredLevel | None:
    return db.execute(
        select(ts_models.TrainingStatusDeclaredLevel).where(ts_models.TrainingStatusDeclaredLevel.user_id == user_id)
    ).scalar_one_or_none()


def _declared_level_read(row: ts_models.TrainingStatusDeclaredLevel | None) -> ts_schema.DeclaredLevelRead:
    if row is None:
        return ts_schema.DeclaredLevelRead(
            race_kind=None, race_seconds=None, race_day=None, vma_kmh=None, vma_day=None, version=0
        )
    return ts_schema.DeclaredLevelRead.model_validate(row, from_attributes=True)


def get_declared_level(user_id: uuid.UUID, db: Session) -> ts_schema.DeclaredLevelRead:
    """Return the race time and VMA a user gave, all empty at version 0 until first saved.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The declared level.
    """
    return _declared_level_read(_declared_level_row(user_id, db))


def save_declared_level(
    user_id: uuid.UUID, level: ts_schema.DeclaredLevel, if_match: str, db: Session
) -> ts_schema.DeclaredLevelRead:
    """Stage the declared level, replacing the one the client read; every field null clears it.

    Args:
        user_id: The athlete.
        level: The new declared level.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved level.

    Raises:
        PreconditionFailedError: The level changed since the client read it.
    """
    row = _declared_level_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "declared level")
    if row is None:
        row = ts_models.TrainingStatusDeclaredLevel(user_id=user_id)
        db.add(row)
    row.race_kind, row.race_seconds, row.race_day = level.race_kind, level.race_seconds, level.race_day
    row.vma_kmh, row.vma_day = level.vma_kmh, level.vma_day
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The declared level was modified by someone else; re-read it and retry"
        ) from err
    return _declared_level_read(row)


def _intent_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusIntent | None:
    return db.execute(
        select(ts_models.TrainingStatusIntent).where(ts_models.TrainingStatusIntent.user_id == user_id)
    ).scalar_one_or_none()


def _intent_read(row: ts_models.TrainingStatusIntent | None) -> ts_schema.IntentRead:
    if row is None:
        return ts_schema.IntentRead(intent="normal", version=0)
    return ts_schema.IntentRead.model_validate(row, from_attributes=True)


def get_intent(user_id: uuid.UUID, db: Session) -> ts_schema.IntentRead:
    """Return the state of mind of a user, normal at version 0 until first saved.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The state of mind.
    """
    return _intent_read(_intent_row(user_id, db))


def save_intent(user_id: uuid.UUID, intent: ts_schema.Intent, if_match: str, db: Session) -> ts_schema.IntentRead:
    """Stage the state of mind, replacing the one the client read.

    Args:
        user_id: The athlete.
        intent: The new state of mind.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved state of mind.

    Raises:
        PreconditionFailedError: The state of mind changed since the client read it.
    """
    row = _intent_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "state of mind")
    if row is None:
        row = ts_models.TrainingStatusIntent(user_id=user_id)
        db.add(row)
    row.intent = intent.intent
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The state of mind was modified by someone else; re-read it and retry"
        ) from err
    return _intent_read(row)


def _focus_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusFocus | None:
    return db.execute(
        select(ts_models.TrainingStatusFocus).where(ts_models.TrainingStatusFocus.user_id == user_id)
    ).scalar_one_or_none()


def _focus_last_day(first_day: date, weeks: int) -> date:
    return first_day + timedelta(weeks=weeks, days=-1)


def _running_focus(row: ts_models.TrainingStatusFocus | None, today: date) -> suggest.Focus | None:
    """The choice a row holds on a day: None once cleared, and from the day after the Sunday of its last week."""
    if row is None or row.quality is None or row.weeks is None or row.first_day is None:
        return None
    if _focus_last_day(row.first_day, row.weeks) < today:
        return None
    return suggest.Focus(row.quality, row.first_day, row.weeks)


def _focus_read(row: ts_models.TrainingStatusFocus | None, today: date) -> ts_schema.FocusRead:
    # The read and the engine both go through `_running_focus`, so that they end a choice on the same day.
    focus = _running_focus(row, today)
    version = row.version if row is not None else 0
    if focus is None:
        return ts_schema.FocusRead(quality=None, weeks=None, last_day=None, version=version)
    return ts_schema.FocusRead.model_validate(
        {
            "quality": focus.quality,
            "weeks": focus.weeks,
            "last_day": _focus_last_day(focus.first_day, focus.weeks),
            "version": version,
        }
    )


def get_focus(user_id: uuid.UUID, today: date, db: Session) -> ts_schema.FocusRead:
    """Return the chosen quality of a user as it stands on a day, all empty at version 0 until first saved.

    Args:
        user_id: The athlete.
        today: The day the choice is read on; a choice whose last week ended before it reads empty.
        db: Database session.

    Returns:
        The chosen quality.
    """
    return _focus_read(_focus_row(user_id, db), today)


def get_running_focus(user_id: uuid.UUID, today: date, db: Session) -> suggest.Focus | None:
    """Return the quality a user chose to work on, None when none is running on that day.

    Args:
        user_id: The athlete.
        today: The day the plan is made for.
        db: Database session.

    Returns:
        The running choice, or None.
    """
    return _running_focus(_focus_row(user_id, db), today)


def save_focus(
    user_id: uuid.UUID, focus: ts_schema.Focus, first_day: date, if_match: str, db: Session
) -> ts_schema.FocusRead:
    """Stage the chosen quality, replacing the one the client read; both fields null clear it.

    Args:
        user_id: The athlete.
        focus: The new choice.
        first_day: Monday of the week the choice is saved in, from which its weeks are counted.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved choice.

    Raises:
        PreconditionFailedError: The choice changed since the client read it.
    """
    row = _focus_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "chosen quality")
    if row is None:
        row = ts_models.TrainingStatusFocus(user_id=user_id)
        db.add(row)
    row.quality, row.weeks = focus.quality, focus.weeks
    row.first_day = first_day if focus.quality is not None else None
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The chosen quality was modified by someone else; re-read it and retry"
        ) from err
    return _focus_read(row, first_day)


def _move_read(row: ts_models.TrainingStatusMove) -> ts_schema.Move:
    return ts_schema.Move.model_validate(row)


def get_moves(user_id: uuid.UUID, week_start: date, db: Session) -> list[ts_schema.Move]:
    """Return the sessions a user moved in one week.

    Args:
        user_id: The athlete.
        week_start: Monday of the week.
        db: Database session.

    Returns:
        The moves.
    """
    rows = db.execute(
        select(ts_models.TrainingStatusMove)
        .where(ts_models.TrainingStatusMove.user_id == user_id, ts_models.TrainingStatusMove.week_start == week_start)
        .order_by(ts_models.TrainingStatusMove.day)
    ).scalars()
    return [_move_read(row) for row in rows]


def replace_move(
    user_id: uuid.UUID, week_start: date, role: ts_schema.SessionRole, day: date, db: Session
) -> ts_schema.Move:
    """Stage a move, in place of an earlier move of the same session that week.

    Args:
        user_id: The athlete.
        week_start: Monday of the week.
        role: The session moved.
        day: Its new day.
        db: Database session.

    Returns:
        The move.
    """
    db.execute(
        delete(ts_models.TrainingStatusMove).where(
            ts_models.TrainingStatusMove.user_id == user_id,
            ts_models.TrainingStatusMove.week_start == week_start,
            ts_models.TrainingStatusMove.role == role,
        )
    )
    row = ts_models.TrainingStatusMove(user_id=user_id, week_start=week_start, role=role, day=day)
    db.add(row)
    db.flush()
    return _move_read(row)


def save_suggestion(user_id: uuid.UUID, day: date, suggestion: dict[str, Any], db: Session) -> None:
    """Stage the suggestion of a day, in place of the one kept for that day.

    Args:
        user_id: The athlete.
        day: The day the suggestion is for.
        suggestion: The suggestion, as the route sends it.
        db: Database session.
    """
    stmt = insert(ts_models.TrainingStatusSuggestion).values(user_id=user_id, day=day, suggestion=suggestion)
    db.execute(
        stmt.on_conflict_do_update(
            constraint="uq_training_status_suggestions_user_day",
            set_={"suggestion": stmt.excluded.suggestion},
            where=ts_models.TrainingStatusSuggestion.suggestion.is_distinct_from(stmt.excluded.suggestion),
        )
    )


def get_suggestions(user_id: uuid.UUID, first: date, last: date, db: Session) -> dict[date, dict[str, Any]]:
    """Return the suggestions kept for a user from one day to another.

    Args:
        user_id: The athlete.
        first: First day, included.
        last: Last day, included.
        db: Database session.

    Returns:
        Each suggestion, as the route sent it, by the day it is for.
    """
    rows = db.execute(
        select(ts_models.TrainingStatusSuggestion).where(
            ts_models.TrainingStatusSuggestion.user_id == user_id,
            ts_models.TrainingStatusSuggestion.day >= first,
            ts_models.TrainingStatusSuggestion.day <= last,
        )
    ).scalars()
    return {row.day: row.suggestion for row in rows}


def get_suggested_days(user_id: uuid.UUID, first: date, last: date, db: Session) -> dict[date, dict[str, Any]]:
    """Return, from the suggestions kept for a user, the day each was for as the page received it, in part.

    Args:
        user_id: The athlete.
        first: First day, included.
        last: Last day, included.
        db: Database session.

    Returns:
        By day, its kind, reasons, and the type and seconds of its session, which is None when there was none.
    """
    kept = ts_models.TrainingStatusSuggestion
    rows = db.execute(
        select(
            kept.day,
            kept.suggestion[("days", 0, "kind")].as_string(),
            kept.suggestion[("days", 0, "reasons")],
            kept.suggestion[("days", 0, "session", "type")].as_string(),
            kept.suggestion[("days", 0, "session", "seconds")].as_float(),
        ).where(kept.user_id == user_id, kept.day >= first, kept.day <= last)
    )
    return {
        day: {
            "kind": kind,
            "reasons": reasons,
            "session": None if session_type is None else {"type": session_type, "seconds": seconds},
        }
        for day, kind, reasons, session_type, seconds in rows
    }


def get_kept_weeks(user_id: uuid.UUID, first: date, last: date, db: Session) -> dict[date, dict[str, Any]]:
    """Return, from the suggestions kept for a user, what each said of its week and of its race.

    Args:
        user_id: The athlete.
        first: First day, included.
        last: Last day, included.
        db: Database session.

    Returns:
        By day, the kind of its first day, the `block`, `block_week`, `projected` and `projected_km` of its week, and
        the `phase` and `race_day` of its goal; each None when the suggestion held none.
    """
    kept = ts_models.TrainingStatusSuggestion
    rows = db.execute(
        select(
            kept.day,
            kept.suggestion[("days", 0, "kind")].as_string(),
            kept.suggestion[("week", "block")].as_string(),
            kept.suggestion[("week", "block_week")].as_integer(),
            kept.suggestion[("week", "projected")].as_float(),
            kept.suggestion[("week", "projected_km")].as_float(),
            kept.suggestion[("goal", "phase")].as_string(),
            kept.suggestion[("goal", "day")].as_string(),
        ).where(kept.user_id == user_id, kept.day >= first, kept.day <= last)
    )
    return {
        day: {
            "kind": kind,
            "block": block,
            "block_week": block_week,
            "projected": projected,
            "projected_km": projected_km,
            "phase": phase,
            "race_day": None if race_day is None else date.fromisoformat(race_day),
        }
        for day, kind, block, block_week, projected, projected_km, phase, race_day in rows
    }


def delete_move(user_id: uuid.UUID, move_id: uuid.UUID, db: Session) -> bool:
    """Stage the removal of a move.

    Args:
        user_id: The athlete.
        move_id: The move.
        db: Database session.

    Returns:
        Whether the user had such a move.
    """
    matched = core_database.rowcount(
        db,
        delete(ts_models.TrainingStatusMove).where(
            ts_models.TrainingStatusMove.id == move_id, ts_models.TrainingStatusMove.user_id == user_id
        ),
    )
    db.flush()
    return bool(matched)


def _fatigue_row(user_id: uuid.UUID, day: date, db: Session) -> ts_models.TrainingStatusFatigue | None:
    fatigue = ts_models.TrainingStatusFatigue
    return db.execute(select(fatigue).where(fatigue.user_id == user_id, fatigue.date == day)).scalar_one_or_none()


def _fatigue_read(day: date, row: ts_models.TrainingStatusFatigue | None) -> ts_schema.FatigueRatingRead:
    if row is None:
        return ts_schema.FatigueRatingRead(date=day, rating=None, version=0)
    return ts_schema.FatigueRatingRead(date=day, rating=row.rating, version=row.version)


def get_fatigue_rating(user_id: uuid.UUID, day: date, db: Session) -> ts_schema.FatigueRatingRead:
    """Return how tired the athlete felt on a day, unrated at version 0 while the day has no row.

    Args:
        user_id: The athlete.
        day: The day.
        db: Database session.

    Returns:
        The rating of the day.
    """
    return _fatigue_read(day, _fatigue_row(user_id, day, db))


def save_fatigue_rating(
    user_id: uuid.UUID, day: date, level: ts_schema.FatigueLevel, if_match: str, db: Session
) -> ts_schema.FatigueRatingRead:
    """Stage how tired the athlete felt on a day, replacing the rating the client read.

    A cleared rating keeps its row at a null rating: deleted, the row would start again at version 1, and a
    client still holding that version would write over the clearing unrefused.

    Args:
        user_id: The athlete.
        day: The day rated.
        level: The rating; null clears it.
        if_match: The version the client read, 0 while the day has no row.
        db: Database session.

    Returns:
        The saved rating; a day cleared before it was ever rated stays without a row, at version 0.

    Raises:
        PreconditionFailedError: The day's rating changed since the client read it.
    """
    row = _fatigue_row(user_id, day, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "fatigue rating")
    if row is None:
        if level.rating is None:
            return _fatigue_read(day, None)
        row = ts_models.TrainingStatusFatigue(user_id=user_id, date=day)
        db.add(row)
    row.rating = level.rating
    try:
        db.flush()
    except IntegrityError as err:
        # Another client rated the day first at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The fatigue rating was modified by someone else; re-read it and retry"
        ) from err
    return _fatigue_read(day, row)


def _settings_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusSettings | None:
    return db.execute(
        select(ts_models.TrainingStatusSettings).where(ts_models.TrainingStatusSettings.user_id == user_id)
    ).scalar_one_or_none()


def _settings_read(row: ts_models.TrainingStatusSettings | None) -> ts_schema.SettingsRead:
    if row is None:
        return ts_schema.SettingsRead(easy_hr=None, version=0)
    return ts_schema.SettingsRead(easy_hr=row.easy_hr, version=row.version)


def get_settings(user_id: uuid.UUID, db: Session) -> ts_schema.SettingsRead:
    """Return what the athlete told the module about themselves, empty at version 0 until first saved.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The settings.
    """
    return _settings_read(_settings_row(user_id, db))


def save_settings(
    user_id: uuid.UUID, settings: ts_schema.Settings, if_match: str, db: Session
) -> ts_schema.SettingsRead:
    """Stage what the athlete tells the module about themselves on their one row, replacing what the client read.

    Args:
        user_id: The athlete.
        settings: The settings; a null value clears it and keeps the row.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved settings.

    Raises:
        PreconditionFailedError: The settings changed since the client read them.
    """
    row = _settings_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "settings")
    if row is None:
        row = ts_models.TrainingStatusSettings(user_id=user_id)
        db.add(row)
    row.easy_hr = settings.easy_hr
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The settings were modified by someone else; re-read them and retry"
        ) from err
    return _settings_read(row)


def _analysis_row(user_id: uuid.UUID, activity_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusActivity | None:
    return db.execute(
        select(ts_models.TrainingStatusActivity).where(
            ts_models.TrainingStatusActivity.user_id == user_id,
            ts_models.TrainingStatusActivity.activity_id == activity_id,
        )
    ).scalar_one_or_none()


def analysis_exists(user_id: uuid.UUID, activity_id: uuid.UUID, db: Session) -> bool:
    """Return whether a user has an analysis of an activity.

    Args:
        user_id: The athlete.
        activity_id: The activity.
        db: Database session.

    Returns:
        Whether the analysis exists.
    """
    row = ts_models.TrainingStatusActivity
    found = select(row.id).where(row.user_id == user_id, row.activity_id == activity_id)
    return db.execute(found).first() is not None


def update_race_flag(
    user_id: uuid.UUID, activity_id: uuid.UUID, is_race: bool | None, if_match: str, db: Session
) -> int | None:
    """Stage whether a run of the user was a race, at the version of the run the client read.

    The run is looked for before its version is compared: a run of someone else is not found, whatever the
    version sent.

    Args:
        user_id: The runner.
        activity_id: The run.
        is_race: True or False, or None to let the engine decide.
        if_match: The version of the run the client read.
        db: Database session.

    Returns:
        The version of the run's flags, or None when the user has no analysis of that run.

    Raises:
        PreconditionFailedError: The run's flags changed since the client read them.
    """
    row = _analysis_row(user_id, activity_id, db)
    if row is None:
        return None
    core_etag.require_if_match(if_match, row.version, "activity analysis")
    row.is_race = is_race
    db.flush()
    return row.version


def update_effort_flag(
    user_id: uuid.UUID, activity_id: uuid.UUID, ignored: bool, if_match: str, db: Session
) -> int | None:
    """Stage whether a run of the user is kept out of the efforts that set the level, at the version it read.

    The run is looked for before its version is compared, as for the race flag.

    Args:
        user_id: The runner.
        activity_id: The run.
        ignored: True to keep the run out.
        if_match: The version of the run the client read.
        db: Database session.

    Returns:
        The version of the run's flags, or None when the user has no analysis of that run.

    Raises:
        PreconditionFailedError: The run's flags changed since the client read them.
    """
    row = _analysis_row(user_id, activity_id, db)
    if row is None:
        return None
    core_etag.require_if_match(if_match, row.version, "activity analysis")
    row.ignore_effort = ignored
    db.flush()
    return row.version


@dataclass(frozen=True)
class AnalysisValues:
    """The analysis of an activity as it is stored.

    Attributes:
        engine_version: Version of the analysis engine.
        analysed_at: When it was analysed.
        track_lock_id: Track lock the analysis read, if any.
        day: Local day of the activity.
        sport: Sport.
        sub_sport: Sub sport.
        hr_source: Where the heart rate comes from.
        minutes: Recorded duration, in minutes.
        moving_seconds: Time moving, in seconds.
        distance: Distance, in metres.
        ascent: Elevation gain, in metres.
        hr_score: Share of moving time with a valid heart rate.
        speed_score: Share of moving time with a valid speed.
        gap_factor: Grade adjusted speed over raw speed.
        details: Flags, best efforts and steady blocks.
    """

    engine_version: int
    analysed_at: datetime
    track_lock_id: uuid.UUID | None
    day: date
    sport: str
    sub_sport: str
    hr_source: str
    minutes: float
    moving_seconds: int
    distance: float
    ascent: float
    hr_score: float
    speed_score: float
    gap_factor: float
    details: dict[str, Any]


@dataclass(frozen=True)
class StoredAnalysis:
    """The analysis of an activity as the status reads it, under the names of its columns.

    Attributes:
        activity_id: The activity.
        day: Local day of the activity.
        sport: Sport.
        sub_sport: Sub sport.
        hr_source: Where the heart rate comes from.
        minutes: Recorded duration, in minutes.
        moving_seconds: Time moving, in seconds.
        distance: Distance, in metres.
        ascent: Elevation gain, in metres.
        hr_score: Share of moving time with a valid heart rate.
        speed_score: Share of moving time with a valid speed.
        gap_factor: Grade adjusted speed over raw speed.
        details: Flags, best efforts, steady blocks and lap speeds.
        is_race: Whether the athlete says it was a race, None to let the engine decide.
        ignore_effort: Whether the athlete keeps it out of the efforts that set the level.
        version: Version of those two flags, read with them.
    """

    activity_id: uuid.UUID
    day: date
    sport: str
    sub_sport: str | None
    hr_source: str
    minutes: float
    moving_seconds: int
    distance: float
    ascent: float
    hr_score: float
    speed_score: float
    gap_factor: float
    details: dict[str, Any] | None
    is_race: bool | None
    ignore_effort: bool
    version: int


@dataclass(frozen=True)
class StoredRating:
    """A fatigue rating as stored, unchecked: the column holds no bound.

    Attributes:
        date: Day rated.
        rating: 1 (fresh) to 5 (exhausted).
    """

    date: date
    rating: int


def get_analysed_lock_ids(
    user_id: uuid.UUID, activity_ids: Collection[uuid.UUID], db: Session
) -> dict[uuid.UUID, uuid.UUID | None]:
    """Return the track lock each analysis of a user read, for those that read one or whose activity is listed.

    Args:
        user_id: The athlete.
        activity_ids: Activities whose analysis is returned even when it read no lock.
        db: Database session.

    Returns:
        The lock id, or None, by activity id.
    """
    row = ts_models.TrainingStatusActivity
    rows = db.execute(
        select(row.activity_id, row.track_lock_id).where(
            row.user_id == user_id, or_(row.track_lock_id.is_not(None), row.activity_id.in_(list(activity_ids)))
        )
    )
    return {activity_id: lock_id for activity_id, lock_id in rows}


def get_up_to_date_activity_ids(
    user_id: uuid.UUID,
    engine_version: int,
    max_attempts: int,
    retry_before: datetime,
    read_again: Collection[uuid.UUID],
    db: Session,
) -> set[uuid.UUID]:
    """Return the activities of a user that have an up to date analysis by an engine version.

    An analysis is not up to date when it failed fewer than ``max_attempts`` times and before ``retry_before``,
    or when its activity is to be read again.

    Args:
        user_id: The athlete.
        engine_version: The engine version an analysis must have been made by.
        max_attempts: Failed analyses after which an activity is no longer tried again.
        retry_before: A failed analysis made before this is tried again.
        read_again: Activities analysed again whatever their analysis.
        db: Database session.

    Returns:
        The activity ids.
    """
    row = ts_models.TrainingStatusActivity
    retry = and_(row.failed_attempts > 0, row.failed_attempts < max_attempts, row.analysed_at < retry_before)
    done = select(row.activity_id).where(
        row.user_id == user_id,
        row.engine_version == engine_version,
        not_(retry),
        row.activity_id.not_in(list(read_again)),
    )
    return set(db.execute(done).scalars())


def save_analysis(
    activity_id: uuid.UUID, user_id: uuid.UUID, values: AnalysisValues, failed: bool, db: Session
) -> None:
    """Stage the analysis of an activity, in place of an earlier one.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        values: The analysis.
        failed: Whether the analysis failed, which counts one more attempt; a success clears the count.
        db: Database session.
    """
    row = ts_models.TrainingStatusActivity
    columns = asdict(values)
    matched = core_database.rowcount(
        db,
        update(row)
        .where(row.activity_id == activity_id)
        .values(failed_attempts=row.failed_attempts + 1 if failed else 0, **columns),
    )
    if not matched:
        db.add(row(activity_id=activity_id, user_id=user_id, failed_attempts=1 if failed else 0, **columns))
    db.flush()


def _stored_analysis(row: ts_models.TrainingStatusActivity) -> StoredAnalysis:
    return StoredAnalysis(
        activity_id=row.activity_id,
        day=row.day,
        sport=row.sport,
        sub_sport=row.sub_sport,
        hr_source=row.hr_source,
        minutes=row.minutes,
        moving_seconds=row.moving_seconds,
        distance=row.distance,
        ascent=row.ascent,
        hr_score=row.hr_score,
        speed_score=row.speed_score,
        gap_factor=row.gap_factor,
        details=row.details,
        is_race=row.is_race,
        ignore_effort=row.ignore_effort,
        version=row.version,
    )


def get_analyses(user_id: uuid.UUID, engine_version: int, db: Session) -> list[StoredAnalysis]:
    """Return the analyses of a user made by an engine version.

    Args:
        user_id: The athlete.
        engine_version: The engine version.
        db: Database session.

    Returns:
        The analyses.
    """
    row = ts_models.TrainingStatusActivity
    rows = db.execute(select(row).where(row.user_id == user_id, row.engine_version == engine_version)).scalars()
    return [_stored_analysis(analysed) for analysed in rows]


def get_analysis(user_id: uuid.UUID, activity_id: uuid.UUID, db: Session) -> StoredAnalysis | None:
    """Return the analysis of an activity of a user.

    Args:
        user_id: The athlete.
        activity_id: The activity.
        db: Database session.

    Returns:
        The analysis, or None when the user has none of that activity.
    """
    row = _analysis_row(user_id, activity_id, db)
    return _stored_analysis(row) if row is not None else None


def save_lap_speeds(user_id: uuid.UUID, activity_id: uuid.UUID, speeds: dict[str, Any], db: Session) -> None:
    """Stage the flat-equivalent speed of each lap beside the rest of an analysis.

    Args:
        user_id: The athlete.
        activity_id: The activity.
        speeds: The speed of each lap by lap id.
        db: Database session.

    Raises:
        NotFoundError: The user has no analysis of that activity.
    """
    row = ts_models.TrainingStatusActivity
    owned = and_(row.user_id == user_id, row.activity_id == activity_id)
    stored = db.execute(select(row.details).where(owned)).one_or_none()
    if stored is None:
        raise core_exceptions.NotFoundError("Activity analysis not found")
    db.execute(update(row).where(owned).values(details={**(stored.details or {}), "lap_speeds": speeds}))
    db.flush()


def get_analysis_stamp(user_id: uuid.UUID, db: Session) -> tuple[int, datetime | None, int]:
    """Return how many analyses a user has, when the last one was made and the sum of their versions.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The count, the time of the last analysis or None, and the sum of the versions, 0 without an analysis.
    """
    row = ts_models.TrainingStatusActivity
    stamp = select(func.count(), func.max(row.analysed_at), func.coalesce(func.sum(row.version), 0))
    count, last, versions = db.execute(stamp.where(row.user_id == user_id)).one()
    return count, last, versions


def count_race_flags(user_id: uuid.UUID, db: Session) -> int:
    """Return how many analyses of a user the athlete marked as a race or not.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The count.
    """
    row = ts_models.TrainingStatusActivity
    return db.scalar(select(func.count()).select_from(row).where(row.user_id == user_id, row.is_race.is_not(None))) or 0


def get_fatigue_ratings(user_id: uuid.UUID, db: Session) -> list[StoredRating]:
    """Return every fatigue rating of a user.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The ratings.
    """
    rows = db.execute(
        select(ts_models.TrainingStatusFatigue).where(ts_models.TrainingStatusFatigue.user_id == user_id)
    ).scalars()
    return [StoredRating(date=row.date, rating=row.rating) for row in rows if row.rating is not None]


def get_fatigue_stamp(user_id: uuid.UUID, db: Session) -> tuple[int, int]:
    """Return how many days a user rated and the sum of the versions of their fatigue rows.

    A cleared day is not counted, but its row's version is summed: clearing a rating, then rating the day again,
    each give a stamp of their own.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The count of rated days, and the sum of the versions, 0 without a row.
    """
    fatigue = ts_models.TrainingStatusFatigue
    stamp = select(func.count(fatigue.rating), func.coalesce(func.sum(fatigue.version), 0))
    count, versions = db.execute(stamp.where(fatigue.user_id == user_id)).one()
    return count, versions


def get_easy_hr(user_id: uuid.UUID, db: Session) -> int | None:
    """Return the heart rate up to which talking stays easy, as the athlete gave it.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The heart rate, or None when not given.
    """
    settings = ts_models.TrainingStatusSettings
    return db.scalar(select(settings.easy_hr).where(settings.user_id == user_id))


def get_settings_version(user_id: uuid.UUID, db: Session) -> int:
    """Return the version of a user's settings row.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The version, 0 without a row.
    """
    settings = ts_models.TrainingStatusSettings
    version = select(func.coalesce(func.sum(settings.version), 0))
    return db.execute(version.where(settings.user_id == user_id)).scalar_one()
