"""Garmin Connect request and response shapes."""

import uuid
from datetime import date as datetime_date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

import core.job_status as core_job_status
import core.pagination as core_pagination
import modules.garmin.constants as garmin_constants


class GarminLogin(BaseModel):
    """Credentials a user submits to link Garmin Connect."""

    username: str = Field(min_length=1, max_length=250)
    password: SecretStr = Field(min_length=1, max_length=250)
    is_cn: bool = False

    model_config = ConfigDict(extra="forbid")


class MFARequest(BaseModel):
    """The MFA code a user submits to finish a link attempt."""

    mfa_code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9]+$")

    model_config = ConfigDict(extra="forbid")

    @field_validator("mfa_code", mode="before")
    @classmethod
    def _strip_separators(cls, value: object) -> object:
        """Drop the whitespace and dashes a code is pasted or autofilled with, such as ``123 456``."""
        if isinstance(value, str):
            return "".join(value.split()).replace("-", "")
        return value


class WorkoutSendRequest(BaseModel):
    """The planned session a user sends to the Garmin Connect calendar.

    Attributes:
        date: Day of the session, from today to Sunday of this week.
        kind: The day's run, or strength session A or B.
    """

    date: datetime_date
    kind: Literal["run", "strength_a", "strength_b"]

    model_config = ConfigDict(extra="forbid")


class GarminLinkStatus(core_job_status.JobStatus):
    """Where a Garmin Connect link attempt is.

    Attributes:
        kind: Always ``garmin_link``.
        mfa_required: ``true`` while the login waits for a code the user submits through ``POST /garmin/mfa``;
            ``status`` is ``running`` then.
        error_code: Why the attempt failed; set only when ``status`` is ``failed``.
    """

    kind: Literal["garmin_link"]
    mfa_required: bool = Field(default=False, description="The login waits for an MFA code")
    error_code: garmin_constants.LinkFailure | None = Field(default=None, description="Why the attempt failed")


class GarminSyncStatus(core_job_status.JobStatusOpenFailure):
    """Where a queued Garmin Connect gear or health sync, or a workout send, is.

    Attributes:
        kind: What the sync pulls, as its job kind.
    """

    kind: Literal["garmin_sync_gear", "garmin_sync_health", "garmin_sync_workout"]


class SentWorkout(BaseModel):
    """A workout Endurain put in the user's Garmin Connect library for a day.

    Attributes:
        id: Id of the record Endurain keeps of it.
        day: Local date the workout is planned for.
        kind: What it holds.
        workout_id: Garmin Connect id of the workout.
        is_scheduled: Whether it was put on its day in the calendar.
        scheduled_id: Garmin Connect id of its calendar entry, when Garmin answered with one.
        fingerprint: Digest of the planned run or strength session the workout was built from.
    """

    id: uuid.UUID
    day: datetime_date
    kind: garmin_constants.WorkoutKind
    workout_id: int
    is_scheduled: bool
    scheduled_id: int | None
    fingerprint: str


class SentWorkoutRead(BaseModel):
    """A session sent to the Garmin Connect calendar, and whether it is still the one planned.

    Attributes:
        id: Id of the send.
        date: Day the session was sent for.
        kind: The day's run, or strength session A or B.
        state: ``current`` when the session planned that day is the one on the calendar; ``outdated`` when the
            plan changed since, holds nothing to send any more, or the workout never reached the calendar.
    """

    id: uuid.UUID
    date: datetime_date
    kind: garmin_constants.WorkoutKind
    state: garmin_constants.SentWorkoutState = Field(description="Whether the calendar holds the session planned")


#: One page of the sessions sent from today to Sunday.
SentWorkoutPage = core_pagination.Page[SentWorkoutRead]
