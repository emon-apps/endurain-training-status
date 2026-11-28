"""Persistence of the training status: analyses, pauses, the week plan, fatigue ratings, settings and run flags.

The analysis and the status also read users, activities with their streams and laps, and nights here, for want of
operations their modules publish.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, func, not_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import core.database as core_database
import core.etag as core_etag
import core.exceptions as core_exceptions
import modules.activities.activity.models as activity_models
import modules.activities.activity_laps.models as lap_models
import modules.activities.activity_streams.models as stream_models
import modules.health.health_sleep.models as sleep_models
import modules.training_status.models as ts_models
import modules.training_status.schema as ts_schema
import modules.users.users.models as users_models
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


def _session_days_row(user_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusSessionDays | None:
    return db.execute(
        select(ts_models.TrainingStatusSessionDays).where(ts_models.TrainingStatusSessionDays.user_id == user_id)
    ).scalar_one_or_none()


def _session_days_read(row: ts_models.TrainingStatusSessionDays | None) -> ts_schema.SessionDaysRead:
    if row is None:
        return ts_schema.SessionDaysRead(version=0)
    return ts_schema.SessionDaysRead(
        vo2max=row.vo2max_day, threshold=row.threshold_day, hills=row.hills_day, version=row.version
    )


def get_session_days(user_id: uuid.UUID, db: Session) -> ts_schema.SessionDaysRead:
    """Return the preferred session days of a user, all empty at version 0 until first saved.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The preferred days.
    """
    return _session_days_read(_session_days_row(user_id, db))


def save_session_days(
    user_id: uuid.UUID, days: ts_schema.SessionDays, if_match: str, db: Session
) -> ts_schema.SessionDaysRead:
    """Stage the preferred session days, replacing the ones the client read.

    Args:
        user_id: The athlete.
        days: The new preferred days.
        if_match: The version the client read, 0 before the first save.
        db: Database session.

    Returns:
        The saved days.

    Raises:
        PreconditionFailedError: The days changed since the client read them.
    """
    row = _session_days_row(user_id, db)
    core_etag.require_if_match(if_match, row.version if row else 0, "preferred session days")
    if row is None:
        row = ts_models.TrainingStatusSessionDays(user_id=user_id)
        db.add(row)
    row.vo2max_day, row.threshold_day, row.hills_day = days.vo2max, days.threshold, days.hills
    try:
        db.flush()
    except IntegrityError as err:
        # Another client saved the first version at the same time.
        raise core_exceptions.PreconditionFailedError(
            "The preferred session days were modified by someone else; re-read them and retry"
        ) from err
    return _session_days_read(row)


def _move_read(row: ts_models.TrainingStatusMove) -> ts_schema.Move:
    return ts_schema.Move.model_validate(row)


def get_moves(user_id: uuid.UUID, week_start: date, db: Session) -> list[ts_schema.Move]:
    """Return the sessions a user moved in one week.

    Args:
        user_id: The athlete.
        week_start: Monday of the week.
        db: Database session.

    Returns:
        The moves.
    """
    rows = db.execute(
        select(ts_models.TrainingStatusMove)
        .where(ts_models.TrainingStatusMove.user_id == user_id, ts_models.TrainingStatusMove.week_start == week_start)
        .order_by(ts_models.TrainingStatusMove.day)
    ).scalars()
    return [_move_read(row) for row in rows]


def replace_move(
    user_id: uuid.UUID, week_start: date, role: ts_schema.SessionRole, day: date, db: Session
) -> ts_schema.Move:
    """Stage a move, in place of an earlier move of the same session that week.

    Args:
        user_id: The athlete.
        week_start: Monday of the week.
        role: The session moved.
        day: Its new day.
        db: Database session.

    Returns:
        The move.
    """
    db.execute(
        delete(ts_models.TrainingStatusMove).where(
            ts_models.TrainingStatusMove.user_id == user_id,
            ts_models.TrainingStatusMove.week_start == week_start,
            ts_models.TrainingStatusMove.role == role,
        )
    )
    row = ts_models.TrainingStatusMove(user_id=user_id, week_start=week_start, role=role, day=day)
    db.add(row)
    db.flush()
    return _move_read(row)


def delete_move(user_id: uuid.UUID, move_id: uuid.UUID, db: Session) -> bool:
    """Stage the removal of a move.

    Args:
        user_id: The athlete.
        move_id: The move.
        db: Database session.

    Returns:
        Whether the user had such a move.
    """
    matched = core_database.rowcount(
        db,
        delete(ts_models.TrainingStatusMove).where(
            ts_models.TrainingStatusMove.id == move_id, ts_models.TrainingStatusMove.user_id == user_id
        ),
    )
    db.flush()
    return bool(matched)


def save_fatigue_rating(user_id: uuid.UUID, rating: ts_schema.FatigueRating, db: Session) -> ts_schema.FatigueRating:
    """Stage how tired the athlete felt on a day, in place of an earlier rating of that day.

    Args:
        user_id: The athlete.
        rating: The day and its rating; a null rating removes the day's rating.
        db: Database session.

    Returns:
        The rating as saved.
    """
    row = db.execute(
        select(ts_models.TrainingStatusFatigue).where(
            ts_models.TrainingStatusFatigue.user_id == user_id,
            ts_models.TrainingStatusFatigue.date == rating.date,
        )
    ).scalar_one_or_none()
    if rating.rating is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(ts_models.TrainingStatusFatigue(user_id=user_id, date=rating.date, rating=rating.rating))
    else:
        row.rating = rating.rating
    db.flush()
    return ts_schema.FatigueRating(date=rating.date, rating=rating.rating)


def save_settings(user_id: uuid.UUID, settings: ts_schema.Settings, db: Session) -> ts_schema.Settings:
    """Stage what the athlete tells the module about themselves, on their one settings row.

    Args:
        user_id: The athlete.
        settings: The settings; a null value clears it and keeps the row.
        db: Database session.

    Returns:
        The settings as saved.
    """
    row = db.execute(
        select(ts_models.TrainingStatusSettings).where(ts_models.TrainingStatusSettings.user_id == user_id)
    ).scalar_one_or_none()
    if row is None:
        row = ts_models.TrainingStatusSettings(user_id=user_id)
        db.add(row)
    row.easy_hr = settings.easy_hr
    db.flush()
    return ts_schema.Settings(easy_hr=row.easy_hr)


def _analysis_row(user_id: uuid.UUID, activity_id: uuid.UUID, db: Session) -> ts_models.TrainingStatusActivity | None:
    return db.execute(
        select(ts_models.TrainingStatusActivity).where(
            ts_models.TrainingStatusActivity.user_id == user_id,
            ts_models.TrainingStatusActivity.activity_id == activity_id,
        )
    ).scalar_one_or_none()


def update_race_flag(user_id: uuid.UUID, activity_id: uuid.UUID, is_race: bool | None, db: Session) -> bool:
    """Stage whether a run of the user was a race.

    Args:
        user_id: The runner.
        activity_id: The run.
        is_race: True or False, or None to let the engine decide.
        db: Database session.

    Returns:
        Whether the user has an analysis of that run.
    """
    row = _analysis_row(user_id, activity_id, db)
    if row is None:
        return False
    row.is_race = is_race
    db.flush()
    return True


def update_effort_flag(user_id: uuid.UUID, activity_id: uuid.UUID, ignored: bool, db: Session) -> bool:
    """Stage whether a run of the user is kept out of the efforts that set the level.

    Args:
        user_id: The runner.
        activity_id: The run.
        ignored: True to keep the run out.
        db: Database session.

    Returns:
        Whether the user has an analysis of that run.
    """
    row = _analysis_row(user_id, activity_id, db)
    if row is None:
        return False
    row.ignore_effort = ignored
    db.flush()
    return True


@dataclass(frozen=True)
class Athlete:
    """What the analysis and the status read of a user.

    Attributes:
        max_heart_rate: Maximum heart rate set in the profile, in beats per minute.
        birthdate: Day of birth.
        gender: Gender as stored: male, female or unspecified.
    """

    max_heart_rate: int | None
    birthdate: date | None
    gender: str


@dataclass(frozen=True)
class StoredActivity:
    """What the analysis reads of an activity, under the names of its columns.

    Attributes:
        id: Activity id.
        user_id: Its owner.
        activity_type: Endurain activity type.
        start_time: When it started.
        end_time: When it ended.
        timezone: Its time zone name, if known.
        total_timer_time: Timed duration, in seconds.
        distance: Distance, in metres.
        elevation_gain: Elevation gain, in metres.
    """

    id: uuid.UUID
    user_id: uuid.UUID
    activity_type: int
    start_time: datetime
    end_time: datetime
    timezone: str | None
    total_timer_time: Decimal
    distance: int
    elevation_gain: int | None


@dataclass(frozen=True)
class StoredStream:
    """One stored stream of an activity, handed over as read: an activity holds thousands of points.

    Attributes:
        stream_type: Stream type code.
        stream_waypoints: Its points.
    """

    stream_type: int
    stream_waypoints: list[dict[str, Any]]


@dataclass(frozen=True)
class AnalysisValues:
    """The analysis of an activity as it is stored.

    Attributes:
        engine_version: Version of the analysis engine.
        analysed_at: When it was analysed.
        track_lock_id: Track lock the analysis read, if any.
        day: Local day of the activity.
        sport: Sport.
        sub_sport: Sub sport.
        hr_source: Where the heart rate comes from.
        minutes: Recorded duration, in minutes.
        moving_seconds: Time moving, in seconds.
        distance: Distance, in metres.
        ascent: Elevation gain, in metres.
        hr_score: Share of moving time with a valid heart rate.
        speed_score: Share of moving time with a valid speed.
        gap_factor: Grade adjusted speed over raw speed.
        details: Flags, best efforts and steady blocks.
    """

    engine_version: int
    analysed_at: datetime
    track_lock_id: uuid.UUID | None
    day: date
    sport: str
    sub_sport: str
    hr_source: str
    minutes: float
    moving_seconds: int
    distance: float
    ascent: float
    hr_score: float
    speed_score: float
    gap_factor: float
    details: dict[str, Any]


@dataclass(frozen=True)
class StoredAnalysis:
    """The analysis of an activity as the status reads it, under the names of its columns.

    Attributes:
        activity_id: The activity.
        day: Local day of the activity.
        sport: Sport.
        sub_sport: Sub sport.
        hr_source: Where the heart rate comes from.
        minutes: Recorded duration, in minutes.
        moving_seconds: Time moving, in seconds.
        distance: Distance, in metres.
        ascent: Elevation gain, in metres.
        hr_score: Share of moving time with a valid heart rate.
        speed_score: Share of moving time with a valid speed.
        gap_factor: Grade adjusted speed over raw speed.
        details: Flags, best efforts, steady blocks and lap speeds.
        is_race: Whether the athlete says it was a race, None to let the engine decide.
        ignore_effort: Whether the athlete keeps it out of the efforts that set the level.
    """

    activity_id: uuid.UUID
    day: date
    sport: str
    sub_sport: str | None
    hr_source: str
    minutes: float
    moving_seconds: int
    distance: float
    ascent: float
    hr_score: float
    speed_score: float
    gap_factor: float
    details: dict[str, Any] | None
    is_race: bool | None
    ignore_effort: bool


@dataclass(frozen=True)
class AnalysedActivity:
    """An analysis with what the status reads of its activity.

    Attributes:
        analysis: The analysis.
        name: Name of the activity.
        start_time: When it started.
        workout_rpe: Perceived exertion, 10 to 100.
    """

    analysis: StoredAnalysis
    name: str | None
    start_time: datetime
    workout_rpe: int | None


@dataclass(frozen=True)
class Night:
    """What the status reads of a night, under the names of its columns.

    Attributes:
        date: The night.
        total_sleep_seconds: Time asleep, in seconds.
        resting_heart_rate: Resting heart rate, in beats per minute.
        avg_overnight_hrv: Overnight heart rate variability, in milliseconds.
    """

    date: date
    total_sleep_seconds: int | None
    resting_heart_rate: int | None
    avg_overnight_hrv: int | None


@dataclass(frozen=True)
class StoredRating:
    """A fatigue rating as stored, unchecked: the column holds no bound.

    Attributes:
        date: Day rated.
        rating: 1 (fresh) to 5 (exhausted).
    """

    date: date
    rating: int


@dataclass(frozen=True)
class StoredLap:
    """What the lap labels read of a lap, under the names of its columns.

    Attributes:
        id: Lap id.
        start_time: When it started.
        total_elapsed_time: Elapsed duration, in seconds.
        total_timer_time: Timed duration, in seconds.
        total_distance: Distance, in metres.
        intensity: Step the watch gave it, if any.
    """

    id: uuid.UUID
    start_time: datetime
    total_elapsed_time: Decimal | None
    total_timer_time: Decimal | None
    total_distance: Decimal | None
    intensity: str | None


def _athlete(row: users_models.Users) -> Athlete:
    return Athlete(max_heart_rate=row.max_heart_rate, birthdate=row.birthdate, gender=row.gender)


def get_athlete(user_id: uuid.UUID, db: Session) -> Athlete | None:
    """Return what the analysis reads of a user.

    Args:
        user_id: The user.
        db: Database session.

    Returns:
        The athlete, or None when there is no such user.
    """
    row = db.get(users_models.Users, user_id)
    return _athlete(row) if row is not None else None


def get_activity(activity_id: uuid.UUID, db: Session) -> StoredActivity | None:
    """Return what the analysis reads of an activity.

    Args:
        activity_id: The activity.
        db: Database session.

    Returns:
        The activity, or None when there is no such activity.
    """
    row = db.get(activity_models.Activity, activity_id)
    if row is None:
        return None
    return StoredActivity(
        id=row.id,
        user_id=row.user_id,
        activity_type=row.activity_type,
        start_time=row.start_time,
        end_time=row.end_time,
        timezone=row.timezone,
        total_timer_time=row.total_timer_time,
        distance=row.distance,
        elevation_gain=row.elevation_gain,
    )


def get_streams(activity_id: uuid.UUID, db: Session) -> list[StoredStream]:
    """Return the stored streams of an activity.

    Args:
        activity_id: The activity.
        db: Database session.

    Returns:
        Its streams.
    """
    stream = stream_models.ActivityStreams
    rows = db.execute(select(stream.stream_type, stream.stream_waypoints).where(stream.activity_id == activity_id))
    return [StoredStream(stream_type=stream_type, stream_waypoints=points) for stream_type, points in rows]


def get_user_ids_with_activities(db: Session) -> list[uuid.UUID]:
    """Return every user that has at least one activity.

    Args:
        db: Database session.

    Returns:
        The user ids.
    """
    return list(db.execute(select(activity_models.Activity.user_id).distinct()).scalars())


def get_analysed_lock_ids(
    user_id: uuid.UUID, activity_ids: Collection[uuid.UUID], db: Session
) -> dict[uuid.UUID, uuid.UUID | None]:
    """Return the track lock each analysis of a user read, for those that read one or whose activity is listed.

    Args:
        user_id: The athlete.
        activity_ids: Activities whose analysis is returned even when it read no lock.
        db: Database session.

    Returns:
        The lock id, or None, by activity id.
    """
    row = ts_models.TrainingStatusActivity
    rows = db.execute(
        select(row.activity_id, row.track_lock_id).where(
            row.user_id == user_id, or_(row.track_lock_id.is_not(None), row.activity_id.in_(list(activity_ids)))
        )
    )
    return {activity_id: lock_id for activity_id, lock_id in rows}


def get_pending_activity_ids(
    user_id: uuid.UUID,
    engine_version: int,
    max_attempts: int,
    retry_before: datetime,
    read_again: Collection[uuid.UUID],
    db: Session,
) -> list[uuid.UUID]:
    """Return the activities of a user that have no analysis by an engine version, in one statement.

    An analysis counts as none when it failed fewer than ``max_attempts`` times and before ``retry_before``,
    or when its activity is to be read again.

    Args:
        user_id: The athlete.
        engine_version: The engine version an analysis must have been made by.
        max_attempts: Failed analyses after which an activity is no longer tried again.
        retry_before: A failed analysis made before this is tried again.
        read_again: Activities analysed again whatever their analysis.
        db: Database session.

    Returns:
        The activity ids, newest first.
    """
    row = ts_models.TrainingStatusActivity
    retry = and_(row.failed_attempts > 0, row.failed_attempts < max_attempts, row.analysed_at < retry_before)
    done = select(row.activity_id).where(
        row.user_id == user_id,
        row.engine_version == engine_version,
        not_(retry),
        row.activity_id.not_in(list(read_again)),
    )
    query = (
        select(activity_models.Activity.id)
        .where(activity_models.Activity.user_id == user_id, activity_models.Activity.id.not_in(done))
        .order_by(activity_models.Activity.start_time.desc())
    )
    return list(db.execute(query).scalars())


def save_analysis(
    activity_id: uuid.UUID, user_id: uuid.UUID, values: AnalysisValues, failed: bool, db: Session
) -> None:
    """Stage the analysis of an activity, in place of an earlier one.

    Args:
        activity_id: The activity.
        user_id: Its owner.
        values: The analysis.
        failed: Whether the analysis failed, which counts one more attempt; a success clears the count.
        db: Database session.
    """
    row = db.execute(
        select(ts_models.TrainingStatusActivity).where(ts_models.TrainingStatusActivity.activity_id == activity_id)
    ).scalar_one_or_none()
    if row is None:
        row = ts_models.TrainingStatusActivity(activity_id=activity_id, user_id=user_id)
        db.add(row)
    row.failed_attempts = (row.failed_attempts or 0) + 1 if failed else 0
    row.engine_version = values.engine_version
    row.analysed_at = values.analysed_at
    row.track_lock_id = values.track_lock_id
    row.day = values.day
    row.sport = values.sport
    row.sub_sport = values.sub_sport
    row.hr_source = values.hr_source
    row.minutes = values.minutes
    row.moving_seconds = values.moving_seconds
    row.distance = values.distance
    row.ascent = values.ascent
    row.hr_score = values.hr_score
    row.speed_score = values.speed_score
    row.gap_factor = values.gap_factor
    row.details = values.details
    db.flush()


def require_athlete(user_id: uuid.UUID, db: Session) -> Athlete:
    """Return what the status reads of a user.

    Args:
        user_id: The user.
        db: Database session.

    Returns:
        The athlete.

    Raises:
        NoResultFound: There is no such user.
    """
    return _athlete(db.get_one(users_models.Users, user_id))


def count_activities(user_id: uuid.UUID, db: Session) -> int:
    """Return how many activities a user has, analysed or not.

    Args:
        user_id: The user.
        db: Database session.

    Returns:
        The count.
    """
    activity = activity_models.Activity
    return db.scalar(select(func.count()).select_from(activity).where(activity.user_id == user_id)) or 0


def _stored_analysis(row: ts_models.TrainingStatusActivity) -> StoredAnalysis:
    return StoredAnalysis(
        activity_id=row.activity_id,
        day=row.day,
        sport=row.sport,
        sub_sport=row.sub_sport,
        hr_source=row.hr_source,
        minutes=row.minutes,
        moving_seconds=row.moving_seconds,
        distance=row.distance,
        ascent=row.ascent,
        hr_score=row.hr_score,
        speed_score=row.speed_score,
        gap_factor=row.gap_factor,
        details=row.details,
        is_race=row.is_race,
        ignore_effort=row.ignore_effort,
    )


def get_analysed_activities(user_id: uuid.UUID, engine_version: int, db: Session) -> list[AnalysedActivity]:
    """Return the analyses of a user made by an engine version, with what the status reads of their activity.

    Args:
        user_id: The athlete.
        engine_version: The engine version.
        db: Database session.

    Returns:
        The analysed activities.
    """
    row, activity = ts_models.TrainingStatusActivity, activity_models.Activity
    rows = db.execute(
        select(row, activity.name, activity.start_time, activity.workout_rpe)
        .join(activity, activity.id == row.activity_id)
        .where(row.user_id == user_id, row.engine_version == engine_version)
    )
    return [
        AnalysedActivity(analysis=_stored_analysis(analysed), name=name, start_time=start, workout_rpe=rpe)
        for analysed, name, start, rpe in rows
    ]


def get_analysis(user_id: uuid.UUID, activity_id: uuid.UUID, db: Session) -> StoredAnalysis | None:
    """Return the analysis of an activity of a user.

    Args:
        user_id: The athlete.
        activity_id: The activity.
        db: Database session.

    Returns:
        The analysis, or None when the user has none of that activity.
    """
    row = _analysis_row(user_id, activity_id, db)
    return _stored_analysis(row) if row is not None else None


def save_lap_speeds(user_id: uuid.UUID, activity_id: uuid.UUID, speeds: dict[str, Any], db: Session) -> None:
    """Stage the flat-equivalent speed of each lap beside the rest of an analysis.

    Args:
        user_id: The athlete.
        activity_id: The activity.
        speeds: The speed of each lap by lap id.
        db: Database session.

    Raises:
        NotFoundError: The user has no analysis of that activity.
    """
    row = _analysis_row(user_id, activity_id, db)
    if row is None:
        raise core_exceptions.NotFoundError("Activity analysis not found")
    row.details = {**(row.details or {}), "lap_speeds": speeds}
    db.flush()


def get_analysis_stamp(user_id: uuid.UUID, db: Session) -> tuple[int, datetime | None]:
    """Return how many analyses a user has and when the last one was made.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The count, and the time of the last analysis or None.
    """
    row = ts_models.TrainingStatusActivity
    count, last = db.execute(select(func.count(), func.max(row.analysed_at)).where(row.user_id == user_id)).one()
    return count, last


def count_race_flags(user_id: uuid.UUID, db: Session) -> int:
    """Return how many analyses of a user the athlete marked as a race or not.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The count.
    """
    row = ts_models.TrainingStatusActivity
    return db.scalar(select(func.count()).select_from(row).where(row.user_id == user_id, row.is_race.is_not(None))) or 0


def _night(row: sleep_models.HealthSleep) -> Night:
    return Night(
        date=row.date,
        total_sleep_seconds=row.total_sleep_seconds,
        resting_heart_rate=row.resting_heart_rate,
        avg_overnight_hrv=row.avg_overnight_hrv,
    )


def get_nights(user_id: uuid.UUID, db: Session) -> list[Night]:
    """Return every night of a user.

    Args:
        user_id: The user.
        db: Database session.

    Returns:
        The nights.
    """
    rows = db.execute(select(sleep_models.HealthSleep).where(sleep_models.HealthSleep.user_id == user_id)).scalars()
    return [_night(row) for row in rows]


def get_recent_nights(user_id: uuid.UUID, limit: int, db: Session) -> list[Night]:
    """Return the last nights of a user.

    Args:
        user_id: The user.
        limit: How many nights.
        db: Database session.

    Returns:
        The nights, newest first.
    """
    sleep = sleep_models.HealthSleep
    rows = db.execute(
        select(sleep.date, sleep.total_sleep_seconds, sleep.resting_heart_rate, sleep.avg_overnight_hrv)
        .where(sleep.user_id == user_id)
        .order_by(sleep.date.desc())
        .limit(limit)
    )
    return [
        Night(date=day, total_sleep_seconds=seconds, resting_heart_rate=resting, avg_overnight_hrv=hrv)
        for day, seconds, resting, hrv in rows
    ]


def count_nights(user_id: uuid.UUID, db: Session) -> int:
    """Return how many nights a user has.

    Args:
        user_id: The user.
        db: Database session.

    Returns:
        The count.
    """
    sleep = sleep_models.HealthSleep
    return db.scalar(select(func.count()).select_from(sleep).where(sleep.user_id == user_id)) or 0


def get_fatigue_ratings(user_id: uuid.UUID, db: Session) -> list[StoredRating]:
    """Return every fatigue rating of a user.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The ratings.
    """
    rows = db.execute(
        select(ts_models.TrainingStatusFatigue).where(ts_models.TrainingStatusFatigue.user_id == user_id)
    ).scalars()
    return [StoredRating(date=row.date, rating=row.rating) for row in rows]


def count_fatigue_ratings(user_id: uuid.UUID, db: Session) -> int:
    """Return how many fatigue ratings a user has.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The count.
    """
    fatigue = ts_models.TrainingStatusFatigue
    return db.scalar(select(func.count()).select_from(fatigue).where(fatigue.user_id == user_id)) or 0


def get_easy_hr(user_id: uuid.UUID, db: Session) -> int | None:
    """Return the heart rate up to which talking stays easy, as the athlete gave it.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The heart rate, or None when not given.
    """
    settings = ts_models.TrainingStatusSettings
    return db.scalar(select(settings.easy_hr).where(settings.user_id == user_id))


def get_laps(activity_id: uuid.UUID, db: Session) -> list[StoredLap]:
    """Return the laps of an activity.

    Args:
        activity_id: The activity.
        db: Database session.

    Returns:
        The laps, in the order they were run.
    """
    lap = lap_models.ActivityLaps
    rows = db.execute(select(lap).where(lap.activity_id == activity_id).order_by(lap.start_time)).scalars()
    return [
        StoredLap(
            id=row.id,
            start_time=row.start_time,
            total_elapsed_time=row.total_elapsed_time,
            total_timer_time=row.total_timer_time,
            total_distance=row.total_distance,
            intensity=row.intensity,
        )
        for row in rows
    ]
