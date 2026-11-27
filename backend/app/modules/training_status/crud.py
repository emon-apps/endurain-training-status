"""Declared pauses of the training status."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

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
