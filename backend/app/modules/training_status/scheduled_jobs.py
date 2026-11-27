"""Scheduled work of the training status module."""

import core.scheduler as core_scheduler
import modules.training_status.service as ts_service


def recurring_jobs() -> tuple[core_scheduler.ScheduledJob, ...]:
    """Return the training status module's recurring scheduled jobs.

    Returns:
        The module's scheduled jobs, for the composition root to register.
    """
    return (
        core_scheduler.ScheduledJob(
            ts_service.refresh_all,
            1,
            "analyse new activities for the training status",
        ),
    )
