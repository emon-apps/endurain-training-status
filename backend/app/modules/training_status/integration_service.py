"""What other modules may ask the training status: the run and the strength sessions suggested from today to Sunday."""

import uuid
from datetime import date
from typing import Any, Literal

from sqlalchemy.orm import Session

import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils
import modules.training_status.planned_strength_utils as ts_planned_strength_utils
import modules.training_status.service as ts_service
import modules.training_status.suggest as ts_suggest
import modules.users.users.integration_service as users_integration


def _suggestion_until_sunday(user_id: uuid.UUID, day: date, db: Session) -> dict[str, Any] | None:
    # The suggestion's own day is the server's today: `get_status` builds it again when the date changes.
    suggestion = ts_service.get_status(user_id, db).get("suggestion")
    if not suggestion or not ts_suggest.today_to_sunday(day, date.fromisoformat(str(suggestion["day"]))):
        return None
    return suggestion


def run_of_day(user_id: uuid.UUID, day: date, db: Session) -> ts_contracts.PlannedRun | None:
    """Return the run suggested to a user for a day from today to Sunday, named in the user's language.

    Args:
        user_id: The runner.
        day: The day whose run to return.
        db: Database session.

    Returns:
        The run, or None when nothing is suggested, the day is past or after Sunday, or it is a rest, pause or race
        day or already run.
    """
    suggestion = _suggestion_until_sunday(user_id, day, db)
    if suggestion is None:
        return None
    language = users_integration.require_user(user_id, db).preferred_language
    return ts_planned_run_utils.planned_run(suggestion, day, language)


def strength_of_day(
    user_id: uuid.UUID, slot: Literal["a", "b"], day: date, db: Session
) -> ts_contracts.PlannedStrength | None:
    """Return a strength session suggested to a user for a day from today to Sunday, with the user's equipment.

    Args:
        user_id: The athlete.
        slot: Session A or session B.
        day: The day the session must be given on.
        db: Database session.

    Returns:
        The session, or None when nothing is suggested, the day is past or after Sunday, or the session is given
        another day or is already done.
    """
    suggestion = _suggestion_until_sunday(user_id, day, db)
    if suggestion is None:
        return None
    equipment = ts_service.read_strength_settings(user_id, db).equipment
    language = users_integration.require_user(user_id, db).preferred_language
    return ts_planned_strength_utils.planned_strength(suggestion, slot, day, equipment, language)


def sessions_to_sunday(user_id: uuid.UUID, db: Session) -> ts_contracts.SessionsToSunday | None:
    """Return the runs and strength sessions suggested to a user from today to Sunday, and those already done.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The sessions, or None when nothing is suggested.
    """
    suggestion = ts_service.get_status(user_id, db).get("suggestion")
    if not suggestion:
        return None
    today = date.fromisoformat(str(suggestion["day"]))
    language = users_integration.require_user(user_id, db).preferred_language
    equipment = ts_service.read_strength_settings(user_id, db).equipment
    days = [date.fromisoformat(str(d["day"])) for d in suggestion["days"]]
    sessions = suggestion["strength"]["sessions"]
    runs = [ts_planned_run_utils.planned_run(suggestion, day, language) for day in days]
    lifting = [
        ts_planned_strength_utils.planned_strength(
            suggestion, s["slot"], date.fromisoformat(str(s["day"])), equipment, language
        )
        for s in sessions
    ]
    return ts_contracts.SessionsToSunday(
        today=today,
        planned=[p for p in (*runs, *lifting) if p is not None and ts_suggest.today_to_sunday(p.day, today)],
        run_days_done=[day for day, d in zip(days, suggestion["days"], strict=True) if d.get("is_done")],
        strength_done=[(s["slot"], date.fromisoformat(str(s["day"]))) for s in sessions if s["is_done"]],
    )
