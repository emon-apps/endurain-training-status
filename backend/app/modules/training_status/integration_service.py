"""What other modules may ask the training status: the run suggested for today."""

import uuid

from sqlalchemy.orm import Session

import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils
import modules.training_status.service as ts_service


def todays_run(user_id: uuid.UUID, db: Session) -> ts_contracts.PlannedRun | None:
    """Return the run suggested to a user for today.

    Args:
        user_id: The runner.
        db: Database session.

    Returns:
        The run, or None when nothing is suggested or today is a rest or pause day.
    """
    suggestion = ts_service.get_status(user_id, db).get("suggestion")
    return ts_planned_run_utils.planned_run(suggestion) if suggestion else None
