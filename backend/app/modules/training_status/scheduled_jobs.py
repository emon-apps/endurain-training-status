"""Scheduled work of the training status module."""

import core.scheduler as core_scheduler
import modules.training_status.service as ts_service

SUGGESTIONS_LOCK_NAME = "training_status_suggestions_record"


def recurring_jobs() -> tuple[core_scheduler.ScheduledJob, ...]:
    """Return the training status module's recurring scheduled jobs.

    Returns:
        The module's scheduled jobs, for the composition root to register.
    """
    return (
        # Without a lock: each process warms its own cache of the statuses.
        core_scheduler.ScheduledJob(
            ts_service.refresh_all,
            1,
            "analyse new activities for the training status",
        ),
        core_scheduler.ScheduledJob(
            ts_service.record_suggestions,
            1,
            "record the training status suggestion of the day",
            lock_name=SUGGESTIONS_LOCK_NAME,
        ),
    )
