"""Scheduled work of the training status: what each replica runs and what one replica runs for all."""

import modules.training_status.scheduled_jobs as ts_scheduled_jobs
import modules.training_status.service as ts_service


def test_the_status_is_prepared_on_every_replica_and_the_suggestions_recorded_on_one():
    jobs = {job.func: job for job in ts_scheduled_jobs.recurring_jobs()}

    assert set(jobs) == {ts_service.refresh_all, ts_service.record_suggestions}
    # each replica warms its own cache of the statuses
    assert jobs[ts_service.refresh_all].lock_name is None
    assert jobs[ts_service.record_suggestions].lock_name == ts_scheduled_jobs.SUGGESTIONS_LOCK_NAME
    assert all(job.minutes == 1 for job in jobs.values())
