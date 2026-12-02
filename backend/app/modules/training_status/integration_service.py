"""What other modules may ask the training status: the run suggested for today."""

import uuid

from sqlalchemy.orm import Session

import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils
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
