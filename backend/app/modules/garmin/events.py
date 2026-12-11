"""Domain event channel names owned by the Garmin Connect module."""

import uuid
from datetime import date
from typing import ClassVar

from jasil.event_versioning import VersionedPayload
from pydantic import ConfigDict, model_validator

import modules.garmin.constants as garmin_constants
import modules.training_status.contracts as ts_contracts

# Published once per accepted gear or health sync when durable jobs are enabled; a durable
# subscriber runs it on a worker. Durable-delivery only: without durable jobs the sync runs on
# the module's in-process pool, so no best-effort bus subscriber exists for it.
GARMIN_SYNC_REQUESTED = "garmin.sync_requested"


class SyncRequestedPayload(VersionedPayload):
    """Validated payload for the ``garmin.sync_requested`` event.

    Attributes:
        user_id: The user whose Garmin Connect account to sync.
        job_id: The job the sync records its state against.
        kind: What to pull.
        start_date: First day of the range; set only for a health sync.
        end_date: Last day of the range; set only for a health sync.
    """

    model_config = ConfigDict(extra="ignore")

    SCHEMA_VERSION: ClassVar[int] = 1

    user_id: uuid.UUID
    job_id: uuid.UUID
    kind: garmin_constants.SyncKind
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def _health_needs_a_range(self) -> "SyncRequestedPayload":
        """Require the date range a health sync reads.

        Returns:
            The validated payload.

        Raises:
            ValueError: When a health sync carries no start or end date.
        """
        if self.kind == garmin_constants.SyncKind.HEALTH and (self.start_date is None or self.end_date is None):
            raise ValueError("A health sync needs start_date and end_date")
        return self


# Published once per accepted workout send when durable jobs are enabled; durable-delivery only, like the sync.
GARMIN_WORKOUT_SEND_REQUESTED = "garmin.workout_send_requested"


class WorkoutSendRequestedPayload(VersionedPayload):
    """Validated payload for the ``garmin.workout_send_requested`` event.

    Attributes:
        user_id: The user whose Garmin Connect account receives the workout.
        job_id: The job the send records its state against.
        run: The run to send, as planned when the user asked; null for a strength session.
        strength: The strength session to send, as planned when the user asked; null for a run.
    """

    model_config = ConfigDict(extra="ignore")

    # Still 1: `strength` is an added optional field, and an event queued with `run` alone stays valid.
    SCHEMA_VERSION: ClassVar[int] = 1

    user_id: uuid.UUID
    job_id: uuid.UUID
    run: ts_contracts.PlannedRun | None = None
    strength: ts_contracts.PlannedStrength | None = None

    @model_validator(mode="after")
    def _one_session(self) -> "WorkoutSendRequestedPayload":
        """Require a run or a strength session, never both.

        Returns:
            The validated payload.

        Raises:
            ValueError: When the payload carries neither or both.
        """
        if (self.run is None) == (self.strength is None):
            raise ValueError("A workout send carries exactly one of run and strength")
        return self

    @property
    def planned(self) -> ts_contracts.PlannedRun | ts_contracts.PlannedStrength:
        """The run or strength session to send.

        Raises:
            ValueError: When the payload carries neither, which its validation refuses.
        """
        if self.run is not None:
            return self.run
        if self.strength is not None:
            return self.strength
        raise ValueError("A workout send carries exactly one of run and strength")

    @classmethod
    def of(
        cls, user_id: uuid.UUID, job_id: uuid.UUID, planned: ts_contracts.PlannedRun | ts_contracts.PlannedStrength
    ) -> "WorkoutSendRequestedPayload":
        """Build the payload of a planned run or strength session.

        Args:
            user_id: The user whose Garmin Connect account receives the workout.
            job_id: The job the send records its state against.
            planned: The run or strength session to send.

        Returns:
            The payload.
        """
        if isinstance(planned, ts_contracts.PlannedRun):
            return cls(user_id=user_id, job_id=job_id, run=planned)
        return cls(user_id=user_id, job_id=job_id, strength=planned)


# Published once per accepted workout removal when durable jobs are enabled; durable-delivery only, like the send.
GARMIN_WORKOUT_REMOVAL_REQUESTED = "garmin.workout_removal_requested"


class WorkoutRemovalRequestedPayload(VersionedPayload):
    """Validated payload for the ``garmin.workout_removal_requested`` event.

    Attributes:
        user_id: The user whose Garmin Connect account holds the workout.
        job_id: The job the removal records its state against.
        sent_id: Id of the record Endurain keeps of the workout sent.
    """

    model_config = ConfigDict(extra="ignore")

    SCHEMA_VERSION: ClassVar[int] = 1

    user_id: uuid.UUID
    job_id: uuid.UUID
    sent_id: uuid.UUID
