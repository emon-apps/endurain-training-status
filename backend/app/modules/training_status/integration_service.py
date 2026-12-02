"""What other modules may ask the training status: the run and the strength sessions suggested for today."""

import uuid
from typing import Literal

from sqlalchemy.orm import Session

import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils
import modules.training_status.planned_strength_utils as ts_planned_strength_utils
import modules.training_status.service as ts_service
import modules.users.users.integration_service as users_integration


def todays_run(user_id: uuid.UUID, db: Session) -> ts_contracts.PlannedRun | None:
    """Return the run suggested to a user for today, named in the user's language.

    Args:
        user_id: The runner.
        db: Database session.

    Returns:
        The run, or None when nothing is suggested or today is a rest or pause day.
    """
    suggestion = ts_service.get_status(user_id, db).get("suggestion")
    if not suggestion:
        return None
    language = users_integration.require_user(user_id, db).preferred_language
    return ts_planned_run_utils.planned_run(suggestion, language)


def todays_strength(user_id: uuid.UUID, slot: Literal["a", "b"], db: Session) -> ts_contracts.PlannedStrength | None:
    """Return a strength session suggested to a user for today, with the exercises of the user's equipment.

    Args:
        user_id: The athlete.
        slot: Session A or session B.
        db: Database session.

    Returns:
        The session, or None when nothing is suggested, the session is given another day or is already done.
    """
    suggestion = ts_service.get_status(user_id, db).get("suggestion")
    if not suggestion:
        return None
    equipment = ts_service.read_strength_settings(user_id, db).equipment
    language = users_integration.require_user(user_id, db).preferred_language
    return ts_planned_strength_utils.planned_strength(suggestion, slot, equipment, language)
