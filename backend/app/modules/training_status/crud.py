"""Declared pauses, preferred session days and moved sessions of the training status."""

import uuid
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import core.database as core_database
import core.etag as core_etag
import core.exceptions as core_exceptions
import modules.training_status.models as ts_models
import modules.training_status.schema as ts_schema
from modules.training_status.engine import suggest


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
        return ts_schema.SessionDaysRead(version=0)
    return ts_schema.SessionDaysRead(
        vo2max=row.vo2max_day, threshold=row.threshold_day, hills=row.hills_day, version=row.version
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
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The preferred session days were modified by someone else; re-read them and retry"
        ) from err
    return _session_days_read(row)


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
