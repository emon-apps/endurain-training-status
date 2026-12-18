"""Training status of a user: activity analysis, the cached status and the athlete's own plan."""

import math
import os
import threading
import uuid
import zlib
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import fitdecode
import jasil.audit as jasil_audit
import numpy as np
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

import core.config as core_config
import core.etag as core_etag
import core.exceptions as core_exceptions
import core.i18n as core_i18n
import core.logger as core_logger
import core.pagination as core_pagination
import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.integration_service as activity_integration
import modules.activities.activity_laps.contracts as activity_laps_contracts
import modules.activities.activity_laps.integration_service as activity_laps_integration
import modules.activities.activity_streams.constants as stream_constants
import modules.activities.activity_streams.integration_service as activity_streams_integration
import modules.activities.activity_track.contracts as activity_track_contracts
import modules.activities.activity_track.integration_service as activity_track_integration
import modules.health.health_sleep.integration_service as health_sleep_integration
import modules.training_status.audit_actions as ts_audit_actions
import modules.training_status.calendar_utils as ts_calendar_utils
import modules.training_status.crud as ts_crud
import modules.training_status.schema as ts_schema
import modules.users.users.integration_service as users_integration
import modules.users.users.schema as users_schema
from core.database import SessionLocal
from modules.training_status import (
    analysis,
    block,
    efforts,
    held,
    laps,
    load,
    past_week,
    predict,
    status,
    suggest,
    track,
)

# Endurain activity type to (sport, sub sport)
logger = core_logger.get_logger(__name__)

SPORTS = {
    1: ("running", "generic"),
    2: ("running", "trail"),
    3: ("running", "virtual"),
    34: ("running", "track"),
    40: ("running", "treadmill"),
    4: ("cycling", "road"),
    5: ("cycling", "gravel"),
    6: ("cycling", "mountain"),
    7: ("cycling", "virtual"),
    27: ("cycling", "commute"),
    28: ("cycling", "indoor"),
    29: ("cycling", "mixed"),
    35: ("cycling", "e_bike"),
    36: ("cycling", "e_mountain"),
    8: ("swimming", "lap"),
    9: ("swimming", "open_water"),
    11: ("walking", "generic"),
    31: ("walking", "indoor"),
    12: ("hiking", "generic"),
    13: ("rowing", "generic"),
    16: ("cross_country_skiing", "generic"),
    19: ("strength", "generic"),
    20: ("strength", "crossfit"),
}
STREAM_CHANNELS = {
    stream_constants.STREAM_TYPE_HR: ("hr",),
    stream_constants.STREAM_TYPE_CADENCE: ("cad",),
    stream_constants.STREAM_TYPE_ELEVATION: ("ele",),
    stream_constants.STREAM_TYPE_SPEED: ("vel",),
    stream_constants.STREAM_TYPE_MAP: ("lat", "lon"),
    stream_constants.STREAM_TYPE_TEMPERATURE: ("temp",),
}
BATCH = 25
USER_PAGE = 100
MAX_ATTEMPTS = 3
# What the data of one activity or one user can raise; anything else is a fault of the code or the platform.
DATA_ERRORS: tuple[type[Exception], ...] = (
    fitdecode.FitError,
    OSError,
    ValueError,
    TypeError,
    ArithmeticError,
    LookupError,
)
# The database refusing the row of one activity, which the savepoint keeps from losing the batch.
ACTIVITY_ERRORS: tuple[type[Exception], ...] = (*DATA_ERRORS, IntegrityError, DataError)
# Share of activities still to analyse above which a status would rest on too partial a history.
MAX_PENDING_SHARE = 0.05
RECENT_NIGHTS = 35
# How far above a time that was run the estimate may sit and the range still stop at that time: the level
# is rounded, and a race is brought back to flat ground. Judgement.
CEILING_TOLERANCE = 0.005
# Seconds set aside below which a data fault is not worth showing. Judgement.
FLAG_MIN_SECONDS = {"hr": 20, "speed": 60, "stride": 180}
HR_MAX_MARGIN = 2  # beats above the profile value before suggesting to raise it
# A long run more than a tenth longer than any of the month before. Judgement.
SPIKE_RATIO = 1.1
SPIKE_DAYS = 30

# `_passing` guards a whole pass of `analyse_pending`, its pending search included. `_running` is raised only once
# the pass has an activity to analyse: the status cache key and `analysing` read it.
_passing: set[uuid.UUID] = set()
_running: set[uuid.UUID] = set()
_lock = threading.Lock()
_cache: dict[uuid.UUID, tuple[tuple[object, ...], dict[str, Any]]] = {}
_summaries: dict[uuid.UUID, dict[uuid.UUID, dict[str, Any]]] = {}
_context: dict[uuid.UUID, dict[str, Any]] = {}
_building: dict[uuid.UUID, threading.Lock] = {}


def hr_max_for(user: users_schema.UserRead) -> tuple[float, str]:
    """Return the maximum heart rate of a user and where it comes from.

    Args:
        user: The athlete, as the users module publishes them.

    Returns:
        The heart rate, and ``profile``, ``age`` or ``default``.
    """
    if user.max_heart_rate:
        return float(user.max_heart_rate), "profile"
    if user.birthdate:
        age = (date.today() - user.birthdate).days / 365.25
        return 208 - 0.7 * age, "age"  # Tanaka 2001
    return 185.0, "default"


def fit_index() -> dict[uuid.UUID, str]:
    """Original files kept by the importer, by activity id."""
    index: dict[uuid.UUID, str] = {}
    folder = core_config.FILES_PROCESSED_DIR
    if not os.path.isdir(folder):
        return index
    for name in os.listdir(folder):
        stem, ext = os.path.splitext(name)
        if ext.lower() != ".fit":
            continue
        try:
            index[uuid.UUID(stem)] = os.path.join(folder, name)
        except ValueError:
            continue
    return index


def load_track(
    activity: activity_contracts.ActivityAnalysisRef, files: dict[uuid.UUID, str], db: Session
) -> track.Track | None:
    """Load the recording of an activity, from its original file or else from its stored streams.

    A part run on an athletics track is laid on its lane.

    Args:
        activity: The activity.
        files: Original files kept by the importer, by activity id.
        db: Database session.

    Returns:
        The recording, or None when the activity has none.
    """
    sport, sub_sport = SPORTS.get(activity.activity_type, ("other", "generic"))
    path = files.get(activity.id)
    loaded = None
    if path:
        # each activity of a multisport file keeps its own copy of the whole file
        start = activity.start_time.astimezone(UTC)
        end = activity.end_time.astimezone(UTC) if activity.end_time else None
        loaded = track.read_fit(path, start, end, multi_only=True)
    else:
        origin = activity.start_time.replace(tzinfo=None)
        streams: dict[str, dict[float, float]] = {}
        for row in activity_streams_integration.list_streams_for_derivation(activity.id, db):
            for key in STREAM_CHANNELS.get(row.stream_type, ()):
                channel = "speed" if key == "vel" else key
                values = streams.setdefault(channel, {})
                for point in row.stream_waypoints or []:
                    if point.get(key) is None or not point.get("time"):
                        continue
                    stamp = datetime.fromisoformat(str(point["time"])).replace(tzinfo=None)
                    values[(stamp - origin).total_seconds()] = float(point[key])
        streams = {k: {t: v for t, v in values.items() if t >= 0} for k, values in streams.items() if values}
        if streams:
            loaded = track.from_streams(activity.start_time, sport, sub_sport, streams)
    if loaded is not None:
        loaded.sport, loaded.sub_sport = sport, sub_sport
        correction = activity_track_integration.get_correction(activity.id, db)
        if correction is not None:
            lay_track_part(loaded, correction)
    return loaded


def lay_track_part(loaded: track.Track, correction: activity_track_contracts.TrackCorrection) -> None:
    """Lay the part of a recording run on an athletics track on its lane: distance, speed and positions."""
    origin = loaded.start.astimezone(UTC)
    first = max(0, math.ceil((correction.started_at - origin).total_seconds()))
    last = min(loaded.n - 1, math.floor((correction.ended_at - origin).total_seconds()))
    if last - first < 2:
        return
    part = slice(first, last + 1)
    laid = activity_track_integration.lay_on_lane(
        correction, origin, np.arange(first, last + 1, dtype=float), loaded.lat[part], loaded.lon[part]
    )
    valid = ~np.isnan(loaded.dist)
    if valid.any():
        grid = np.flatnonzero(valid)
        start, end = np.interp([first, last], grid, loaded.dist[valid])
        # after the track the distance goes on from the laid one
        loaded.dist[last + 1 :] += laid.along_m[-1] - (end - start)
        loaded.dist[part] = start + laid.along_m
    # A second the watch did not record keeps nothing: a speed laid across a stop is near zero, and the smoothed speed
    # would read it in the seconds around. A second recorded without a position is laid, as the lock is there for it.
    recorded = loaded.recorded[part]
    loaded.speed[part] = np.where(recorded, laid.speed_ms, loaded.speed[part])
    loaded.lat[part] = np.where(recorded, laid.lat, loaded.lat[part])
    loaded.lon[part] = np.where(recorded, laid.lon, loaded.lon[part])


def local_day(activity: activity_contracts.ActivityAnalysisRef) -> date:
    """Return the day an activity started on, in its own time zone, or in UTC when that is unknown.

    Args:
        activity: The activity.

    Returns:
        The local day.
    """
    try:
        zone = ZoneInfo(activity.timezone) if activity.timezone else UTC
    except (ZoneInfoNotFoundError, ValueError, OSError):
        # Nothing checks the name when an activity is written. A path is a ValueError; a name longer than the file
        # system allows (250 multi-byte characters fit the column) is an OSError.
        zone = UTC
    return activity.start_time.astimezone(zone).date()


def empty_analysis(activity: activity_contracts.ActivityAnalysisRef) -> analysis.ActivityAnalysis:
    """Activity without any recording (manual entry): keep its duration so it can still receive a typical load."""
    sport, sub_sport = SPORTS.get(activity.activity_type, ("other", "generic"))
    seconds = float(activity.total_timer_time or 0)
    return analysis.ActivityAnalysis(
        sport=sport,
        sub_sport=sub_sport,
        hr_source="none",
        minutes=seconds / 60.0,
        moving_seconds=int(seconds),
        distance=float(activity.distance or 0),
        ascent=float(activity.elevation_gain or 0),
        hr_score=0.0,
        speed_score=0.0,
        gap_factor=1.0,
        stopped_share=0.0,
    )


def finite(value: Any) -> Any:
    """Return the same structure with every NaN or infinite number replaced by None, which JSON columns accept.

    Args:
        value: A number, or dicts, lists and tuples of them.

    Returns:
        The structure, with tuples turned into lists.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: finite(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [finite(item) for item in value]
    return value


def pending_ids(user_id: uuid.UUID, db: Session) -> list[uuid.UUID]:
    """Return the activities of a user that have no up to date analysis.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The activity ids, newest first.
    """
    # A failed analysis is tried again on a later day, a few times at most.
    midnight = datetime.combine(date.today(), datetime.min.time()).astimezone()
    # an activity locked on a track, or unlocked, since it was analysed is read again
    locks = activity_track_integration.get_lock_ids(user_id, db)
    analysed_locks = ts_crud.get_analysed_lock_ids(user_id, locks, db)
    relocked = [activity_id for activity_id, lock_id in analysed_locks.items() if locks.get(activity_id) != lock_id]
    owned = activity_integration.list_owned_activity_ids_newest_first(user_id, db)
    up_to_date = ts_crud.get_up_to_date_activity_ids(
        user_id, analysis.ENGINE_VERSION, MAX_ATTEMPTS, midnight, relocked, db
    )
    return [activity_id for activity_id in owned if activity_id not in up_to_date]


def analyse_pending(user_id: uuid.UUID) -> None:
    """Analyse every activity that has no up to date analysis. Runs in the background."""
    with _lock:
        if user_id in _passing:
            return
        _passing.add(user_id)
    try:
        with SessionLocal() as db:
            user = users_integration.get_user(user_id, db)
            if user is None:
                return
            hr_max, _ = hr_max_for(user)
            files = fit_index()
            ids = pending_ids(user_id, db)
            if ids:
                with _lock:
                    _running.add(user_id)
            locks = activity_track_integration.get_lock_ids(user_id, db)
            for position, activity_id in enumerate(ids):
                activity = activity_integration.get_owned_activity_for_analysis(activity_id, user_id, db)
                if activity is None:
                    continue
                try:
                    loaded = load_track(activity, files, db)
                    result = analysis.analyse(loaded, hr_max) if loaded is not None else empty_analysis(activity)
                    # Written inside the try, so that one activity the database refuses does not lose the batch.
                    with db.begin_nested():
                        store_analysis(activity, result, db, track_lock_id=locks.get(activity_id))
                except ACTIVITY_ERRORS as err:
                    logger.warning("Training status: activity %s not analysed: %s", activity_id, err, exc_info=err)
                    store_analysis(
                        activity, empty_analysis(activity), db, failed=True, track_lock_id=locks.get(activity_id)
                    )
                except Exception:
                    # Counted before it is raised: uncounted, an activity failing in an unforeseen way would stop,
                    # every minute and for ever, the analysis of every activity after it.
                    store_analysis(
                        activity, empty_analysis(activity), db, failed=True, track_lock_id=locks.get(activity_id)
                    )
                    db.commit()
                    raise
                if position % BATCH == BATCH - 1:
                    db.commit()
            db.commit()
    finally:
        with _lock:
            _passing.discard(user_id)
            _running.discard(user_id)


def store_analysis(
    activity: activity_contracts.ActivityAnalysisRef,
    result: analysis.ActivityAnalysis,
    db: Session,
    failed: bool = False,
    track_lock_id: uuid.UUID | None = None,
) -> None:
    """Stage the analysis of an activity, in place of an earlier one.

    Args:
        activity: The activity.
        result: Its analysis.
        db: Database session.
        failed: Whether the analysis failed, which counts one more attempt.
        track_lock_id: Track lock the analysis read, if any.
    """
    repetitions = 0.0
    if not failed:
        repetitions = analysis.repetition_seconds(activity_laps_integration.list_laps_for_derivation(activity.id, db))
    details = {
        "stopped_share": result.stopped_share,
        "hr_seconds": result.hr_seconds,
        "gap_seconds": result.gap_seconds,
        "fast_seconds": result.fast_seconds,
        "repetition_seconds": repetitions,
        "efforts": result.efforts,
        "effort_hr": result.effort_hr,
        "blocks": result.blocks,
        "hr_flags": result.hr_flags,
        "speed_flags": result.speed_flags,
        "sharp_turns": result.sharp_turns,
        "temperature": result.temperature,
    }
    values = ts_crud.AnalysisValues(
        engine_version=analysis.ENGINE_VERSION,
        analysed_at=datetime.now(UTC),
        track_lock_id=track_lock_id,
        day=local_day(activity),
        sport=result.sport,
        sub_sport=result.sub_sport,
        hr_source=result.hr_source,
        minutes=result.minutes,
        moving_seconds=result.moving_seconds,
        distance=result.distance,
        ascent=result.ascent,
        hr_score=result.hr_score,
        speed_score=result.speed_score,
        gap_factor=result.gap_factor,
        details=finite(details),
    )
    ts_crud.save_analysis(activity.id, activity.user_id, values, failed, db)


def int_keys[V](mapping: dict[str, V] | None) -> dict[int, V]:
    """Return a mapping read from a JSON column with its keys back to integers.

    Args:
        mapping: The mapping, or None.

    Returns:
        The mapping, empty for None.
    """
    return {int(k): v for k, v in (mapping or {}).items()}


def load_inputs(
    user_id: uuid.UUID, db: Session
) -> tuple[list[status.Activity], list[status.HealthDay], dict[uuid.UUID, int]]:
    """Load the analysed activities and the nights and fatigue ratings of a user.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The activities, one health day per night or rating, and the version of each activity's flags, read in the
        same row as the flags so that a client never holds a flag older than the version it sends.
    """
    analysed = ts_crud.get_analyses(user_id, analysis.ENGINE_VERSION, db)
    refs = {ref.id: ref for ref in activity_integration.list_owned_activities_for_status(user_id, db)}
    files = fit_index()
    items = []
    versions: dict[uuid.UUID, int] = {}
    for row in analysed:
        activity = refs.get(row.activity_id)
        # its activity was deleted after the analyses were read
        if activity is None:
            continue
        rpe = activity.workout_rpe
        details = row.details or {}
        versions[row.activity_id] = row.version
        items.append(
            status.Activity(
                activity_id=row.activity_id,
                day=row.day,
                name=activity.name or "",
                sport=row.sport,
                sub_sport=row.sub_sport or "generic",
                hr_source=row.hr_source,
                minutes=row.minutes,
                moving_seconds=row.moving_seconds,
                distance=row.distance,
                ascent=row.ascent,
                hr_score=row.hr_score,
                speed_score=row.speed_score,
                gap_factor=row.gap_factor,
                stopped_share=details.get("stopped_share", 0.0),
                hr_seconds=int_keys(details.get("hr_seconds")),
                gap_seconds=int_keys(details.get("gap_seconds")),
                fast_seconds=int_keys(details.get("fast_seconds")),
                repetition_seconds=details.get("repetition_seconds", 0.0),
                efforts=int_keys(details.get("efforts")),
                effort_hr=int_keys(details.get("effort_hr")),
                blocks=details.get("blocks") or [],
                hr_flags=details.get("hr_flags") or {},
                speed_flags=details.get("speed_flags") or {},
                is_race=row.is_race,
                ignored=row.ignore_effort,
                source=files.get(row.activity_id),
                start=activity.start_time,
                rpe=rpe / 10 if rpe is not None else None,
            )
        )
    health: dict[date, status.HealthDay] = {}
    for night in health_sleep_integration.list_health_sleep_nights(user_id, None, db):
        health[night.date] = status.HealthDay(
            day=night.date,
            resting_hr=float(night.resting_heart_rate) if night.resting_heart_rate else None,
            hrv=float(night.avg_overnight_hrv) if night.avg_overnight_hrv else None,
            sleep_seconds=float(night.total_sleep_seconds) if night.total_sleep_seconds else None,
        )
    for rating in ts_crud.get_fatigue_ratings(user_id, db):
        health.setdefault(rating.date, status.HealthDay(day=rating.date)).fatigue = rating.rating
    return items, list(health.values()), versions


def pace(seconds: float, metres: float) -> float:
    """Return the pace of a distance run in a time.

    Args:
        seconds: The time.
        metres: The distance.

    Returns:
        Seconds per kilometre.
    """
    return seconds / (metres / 1000.0)


def notable_flags(a: status.Activity) -> list[dict[str, str | int]]:
    """Data faults long enough to matter, the same list on every screen."""
    out: list[dict[str, str | int]] = []
    for channel, flags in (("hr", a.hr_flags), ("speed", a.speed_flags)):
        for name, seconds in flags.items():
            if seconds >= FLAG_MIN_SECONDS.get(name, FLAG_MIN_SECONDS[channel]):
                out.append({"channel": channel, "name": name, "seconds": seconds})
    return out


def build_status(user_id: uuid.UUID, db: Session) -> dict[str, Any]:
    """Compute the training status of a user and keep what the activity pages need.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The status, as ``TrainingStatus`` describes it.
    """
    user = users_integration.require_user(user_id, db)
    hr_max, hr_max_source = hr_max_for(user)
    total = activity_integration.count_owned_activities(user_id, db)
    pending = len(pending_ids(user_id, db))
    activities, health, versions = load_inputs(user_id, db)
    out: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "activities_total": total,
        "activities_pending": pending,
        "analysing": user_id in _running,
        "engine_version": analysis.ENGINE_VERSION,
    }
    if not activities:
        out["status"] = {
            "code": "insufficient_data",
            "reasons": ["no_activity"],
            "confidence": "low",
            "caution": False,
            "tone": "ok",
        }
        return out
    if total and pending > MAX_PENDING_SHARE * total:
        # Typically after an engine upgrade: wait rather than show a verdict built on part of the history.
        out["status"] = {
            "code": "insufficient_data",
            "reasons": ["analysis_running"],
            "confidence": "low",
            "caution": False,
            "tone": "ok",
        }
        return out

    sex = "female" if str(user.gender) in ("female", "2") else "male"
    easy_hr = ts_crud.get_easy_hr(user_id, db)
    today = date.today()
    pauses = ts_crud.get_pauses(user_id, db)
    paused = _paused_days(pauses, activities, today)
    session_days = ts_crud.get_session_days(user_id, db)
    preferred = {
        kind: day
        for kind, day in (
            ("vo2max", session_days.vo2max),
            ("threshold", session_days.threshold),
            ("hills", session_days.hills),
        )
        if day is not None
    }
    moves = ts_crud.get_moves(user_id, suggest.monday(today), db)
    lifting = ts_crud.get_strength_settings(user_id, db)
    stored = ts_crud.get_goal(user_id, db)
    goal = None
    # A past day is still handed over: `suggest.countdown` keeps the race in phase `after`, its taper weeks out of the
    # usual load, until it drops the goal itself.
    if stored.day is not None and stored.kind is not None and stored.distance_m is not None:
        goal = suggest.Goal(
            stored.day, stored.distance_m, stored.kind, stored.ascent_m or 0.0, target_seconds=stored.target_seconds
        )
    monday = suggest.monday(today)
    first = suggest.first_recorded_goal_day(goal.day, today) if goal is not None else monday
    recorded = ts_crud.get_suggested_days(user_id, first, today - timedelta(days=1), db)
    recorded_roles = {
        day: role
        for day, shown in recorded.items()
        if day >= monday and (role := suggest.recorded_role(shown)) is not None
    }
    recorded_goal_mains = {
        day: main for day, shown in recorded.items() if (main := suggest.recorded_goal_main(shown)) is not None
    }
    kept_weeks = ts_crud.get_kept_weeks(user_id, suggest.planning_floor(today, goal), today - timedelta(days=1), db)
    body, summaries, context = compute_status(
        activities,
        health,
        hr_max,
        hr_max_source,
        sex,
        today,
        easy_hr,
        paused=paused,
        preferred=preferred,
        moves={m.role: m.day for m in moves},
        goal=goal,
        strength_enabled=lifting.enabled,
        strength_equipment=lifting.equipment,
        strength_days={slot: day for slot, day in (("a", lifting.day_a), ("b", lifting.day_b)) if day is not None},
        intent=ts_crud.get_intent(user_id, db).intent,
        recorded_roles=recorded_roles,
        runs_per_week=session_days.runs_per_week,
        declared=declarations_of(ts_crud.get_declared_level(user_id, db)),
        recorded_goal_mains=recorded_goal_mains,
        focus=ts_crud.get_running_focus(user_id, today, db),
        kept_weeks=kept_weeks,
    )
    stamp_versions(body, summaries, versions)
    # published once versioned: the search, the activity page and the past weeks read them without the build lock
    publish(user_id, summaries, context, activities)
    if "suggestion" in body:
        body["suggestion"]["moves"] = [m.model_dump(mode="json") for m in moves]
    out.update(body)
    current = next((p for p in pauses if p.last_day is None and today in paused), None)
    if current:
        out["pause"] = current.model_dump(mode="json")
    return out


def _paused_days(pauses: list[ts_schema.Pause], activities: list[status.Activity], today: date) -> frozenset[date]:
    """Days of the declared pauses; one not ended by hand ends on the eve of the next run."""
    run_days = {a.day for a in activities if a.sport == "running" and a.minutes >= suggest.RUN_MINUTES}
    return suggest.paused_days([(p.first_day, p.last_day) for p in pauses], run_days, today)


def publish(
    user_id: uuid.UUID,
    summaries: dict[uuid.UUID, dict[str, Any]],
    context: dict[str, Any],
    activities: list[status.Activity],
) -> None:
    """Keep what the search, the activity page and the past weeks read of a status just built.

    The past weeks read the activities and their summaries from the context alone, so that one read gives a pair
    from the same build.

    Args:
        user_id: The athlete.
        summaries: The summary of each activity by id.
        context: What the detail of one activity needs.
        activities: The analysed activities the status was built from.
    """
    _summaries[user_id] = summaries
    _context[user_id] = {**context, "activities": activities, "summaries": summaries}


def stamp_versions(
    body: dict[str, Any], summaries: dict[uuid.UUID, dict[str, Any]], versions: dict[uuid.UUID, int]
) -> None:
    """Give each activity of a computed status the version of its flags, which the engine does not know.

    Each list of the body holds summaries of its own, not those kept for the activity pages, so every place
    ``TrainingStatus`` types as an ``ActivitySummary`` is given it here.

    Args:
        body: The status as ``compute_status`` returned it.
        summaries: The summary of each activity, kept for the search and the activity pages.
        versions: The version of each analysed activity.
    """
    predictions = body.get("predictions", {})
    reference = predictions.get("reference")
    shown = [
        *summaries.values(),
        *body.get("races", []),
        *body.get("activities", []),
        *predictions.get("ignored", []),
        *([reference] if reference else []),
    ]
    for summary in shown:
        summary["version"] = versions[summary["activity_id"]]


def start_pause(user_id: uuid.UUID, db: Session) -> ts_schema.Pause:
    """Declare a pause from today. A pause left open and since ended by a run is closed on the eve of that run.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The new pause.

    Raises:
        ConflictError: A pause already lasts.
    """
    for pause in ts_crud.get_pauses(user_id, db):
        if pause.last_day is None:
            runs = ts_crud.get_run_days_after(user_id, pause.first_day, db)
            if not runs:
                raise core_exceptions.ConflictError("A pause already lasts")
            ts_crud.end_pause(user_id, pause.id, min(runs) - timedelta(days=1), db)
    pause = ts_crud.create_pause(user_id, date.today(), db)
    db.commit()
    invalidate(user_id)
    logger.info("Pause started", extra=core_logger.context(user_id=user_id, pause_id=pause.id))
    return pause


def end_pause(user_id: uuid.UUID, pause_id: uuid.UUID, db: Session) -> None:
    """End a pause yesterday, so that today is a day of training again. A pause declared today is removed.

    Args:
        user_id: The athlete.
        pause_id: The pause.
        db: Database session.

    Raises:
        NotFoundError: The athlete has no such pause.
        ConflictError: The pause has already ended.
    """
    pause = next((p for p in ts_crud.get_pauses(user_id, db) if p.id == pause_id), None)
    if pause is None:
        raise core_exceptions.NotFoundError("Pause not found")
    if pause.last_day is not None:
        raise core_exceptions.ConflictError("The pause has already ended")
    runs = ts_crud.get_run_days_after(user_id, pause.first_day, db)
    ts_crud.end_pause(user_id, pause_id, min([date.today(), *runs]) - timedelta(days=1), db)
    db.commit()
    invalidate(user_id)
    logger.info("Pause ended", extra=core_logger.context(user_id=user_id, pause_id=pause_id))


def read_session_days(user_id: uuid.UUID, db: Session) -> ts_schema.SessionDaysRead:
    """Return the weekday the athlete prefers for each kind of session.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The preferred days, empty at version 0 until first saved.
    """
    return ts_crud.get_session_days(user_id, db)


def set_session_days(
    user_id: uuid.UUID, days: ts_schema.SessionDays, db: Session, *, if_match: str
) -> ts_schema.SessionDaysRead:
    """Replace the preferred session days the client read.

    Args:
        user_id: The athlete.
        days: The new preferred days.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved days.

    Raises:
        PreconditionFailedError: The days changed since the client read them.
    """
    with core_etag.refuse_stale_write(
        db, "preferred session days", lambda: True, "The preferred session days were not found"
    ):
        saved = ts_crud.save_session_days(user_id, days, if_match, db)
        db.commit()
    invalidate(user_id)
    logger.debug("Preferred session days saved", extra=core_logger.context(user_id=user_id))
    return saved


def read_strength_settings(user_id: uuid.UUID, db: Session) -> ts_schema.StrengthSettingsRead:
    """Return what the athlete has for strength work and the weekday picked for each session.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The strength settings, switched on with no equipment and no day at version 0 until first saved.
    """
    return ts_crud.get_strength_settings(user_id, db)


def set_strength_settings(
    user_id: uuid.UUID, settings: ts_schema.StrengthSettings, db: Session, *, if_match: str
) -> ts_schema.StrengthSettingsRead:
    """Replace the strength settings the client read.

    Args:
        user_id: The athlete.
        settings: The new strength settings.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved settings.

    Raises:
        PreconditionFailedError: The settings changed since the client read them.
    """
    with core_etag.refuse_stale_write(db, "strength settings", lambda: True, "The strength settings were not found"):
        saved = ts_crud.save_strength_settings(user_id, settings, if_match, db)
        db.commit()
    invalidate(user_id)
    logger.debug("Strength settings saved", extra=core_logger.context(user_id=user_id))
    return saved


def read_goal(user_id: uuid.UUID, db: Session) -> ts_schema.GoalRead:
    """Return the race the athlete aims at.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The goal, empty at version 0 until first saved.
    """
    return ts_crud.get_goal(user_id, db)


def set_goal(user_id: uuid.UUID, goal: ts_schema.Goal, db: Session, *, if_match: str) -> ts_schema.GoalRead:
    """Replace the goal race the client read; every field null removes it.

    Args:
        user_id: The athlete.
        goal: The new goal.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved goal.

    Raises:
        PreconditionFailedError: The goal changed since the client read it.
    """
    with core_etag.refuse_stale_write(db, "goal race", lambda: True, "The goal race was not found"):
        saved = ts_crud.save_goal(user_id, goal, if_match, db)
        db.commit()
    invalidate(user_id)
    logger.debug("Goal race saved", extra=core_logger.context(user_id=user_id))
    return saved


def read_declared_level(user_id: uuid.UUID, db: Session) -> ts_schema.DeclaredLevelRead:
    """Return the race time and the VMA the athlete gave.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The declared level, empty at version 0 until first saved.
    """
    return ts_crud.get_declared_level(user_id, db)


def set_declared_level(
    user_id: uuid.UUID, level: ts_schema.DeclaredLevel, db: Session, *, if_match: str
) -> ts_schema.DeclaredLevelRead:
    """Replace the declared level the client read; every field null clears it.

    Args:
        user_id: The athlete.
        level: The new declared level.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved level.

    Raises:
        PreconditionFailedError: The level changed since the client read it.
    """
    with core_etag.refuse_stale_write(db, "declared level", lambda: True, "The declared level was not found"):
        saved = ts_crud.save_declared_level(user_id, level, if_match, db)
        db.commit()
    invalidate(user_id)
    logger.debug("Declared level saved", extra=core_logger.context(user_id=user_id))
    return saved


def declarations_of(level: ts_schema.DeclaredLevelFields) -> list[predict.Declaration]:
    """What the engine reads of a declared level: the race on its own time, the VMA on six minutes.

    Args:
        level: The declared level.

    Returns:
        The race, then the VMA, each when given.
    """
    out: list[predict.Declaration] = []
    if level.race_kind is not None and level.race_seconds is not None and level.race_day is not None:
        out.append(
            predict.Declaration(
                level.race_day.toordinal(),
                float(level.race_seconds),
                predict.RACE_DISTANCES[level.race_kind] / level.race_seconds,
                predict.SIGMA_DECLARED_RACE,
                marathon=level.race_kind == "marathon",
            )
        )
    if level.vma_kmh is not None and level.vma_day is not None:
        # The VMA is held some six minutes on average (Billat 1994, 1996), where the endurance curve is anchored.
        out.append(
            predict.Declaration(
                level.vma_day.toordinal(), float(predict.MIN_TEST_S), level.vma_kmh / 3.6, predict.SIGMA_DECLARED_VMA
            )
        )
    return out


def read_intent(user_id: uuid.UUID, db: Session) -> ts_schema.IntentRead:
    """Return the state of mind the athlete trains in.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The state of mind, normal at version 0 until first saved.
    """
    return ts_crud.get_intent(user_id, db)


def set_intent(user_id: uuid.UUID, intent: ts_schema.Intent, db: Session, *, if_match: str) -> ts_schema.IntentRead:
    """Replace the state of mind the client read.

    Args:
        user_id: The athlete.
        intent: The new state of mind.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved state of mind.

    Raises:
        PreconditionFailedError: The state of mind changed since the client read it.
    """
    with core_etag.refuse_stale_write(db, "state of mind", lambda: True, "The state of mind was not found"):
        saved = ts_crud.save_intent(user_id, intent, if_match, db)
        db.commit()
    invalidate(user_id)
    logger.debug("State of mind saved", extra=core_logger.context(user_id=user_id))
    return saved


def read_focus(user_id: uuid.UUID, db: Session) -> ts_schema.FocusRead:
    """Return the quality the athlete chose to work on, as it stands today.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The chosen quality, every field but the version null when none is running.
    """
    return ts_crud.get_focus(user_id, date.today(), db)


def set_focus(user_id: uuid.UUID, focus: ts_schema.Focus, db: Session, *, if_match: str) -> ts_schema.FocusRead:
    """Replace the chosen quality the client read; its weeks count from the Monday of this week.

    Args:
        user_id: The athlete.
        focus: The new choice, or both fields null to clear it.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved choice.

    Raises:
        PreconditionFailedError: The choice changed since the client read it.
    """
    with core_etag.refuse_stale_write(db, "chosen quality", lambda: True, "The chosen quality was not found"):
        saved = ts_crud.save_focus(user_id, focus, suggest.monday(date.today()), if_match, db)
        db.commit()
    invalidate(user_id)
    logger.debug("Chosen quality saved", extra=core_logger.context(user_id=user_id))
    return saved


def create_move(user_id: uuid.UUID, move: ts_schema.MoveCreate, db: Session) -> ts_schema.Move:
    """Move a session of this week to another day, in place of an earlier move of the same session.

    Args:
        user_id: The athlete.
        move: The session and its new day.
        db: Database session.

    Returns:
        The move.

    Raises:
        InvalidInputError: The day is not between today and Sunday, or the session is a strength session while
            strength training is turned off, or one that the training status does not offer that day.
    """
    today = date.today()
    if not suggest.today_to_sunday(move.day, today):
        raise core_exceptions.InvalidInputError("A session can only move to a day from today to Sunday")
    if move.role in ("strength_a", "strength_b"):
        if not ts_crud.get_strength_settings(user_id, db).enabled:
            raise core_exceptions.InvalidInputError("Strength training is turned off")
        # The days are those `GET /training_status` offers, read from the same status rather than worked out again.
        suggestion = get_status(user_id, db).get("suggestion")
        sessions = suggestion["strength"]["sessions"] if suggestion else []
        session = next((s for s in sessions if f"strength_{s['slot']}" == move.role), None)
        if session is None or move.day.isoformat() not in session["move_days"]:
            raise core_exceptions.InvalidInputError("This strength session cannot move to that day")
    saved = ts_crud.replace_move(user_id, suggest.monday(today), move.role, move.day, db)
    db.commit()
    invalidate(user_id)
    logger.debug("Session moved", extra=core_logger.context(user_id=user_id, role=move.role))
    return saved


def cancel_move(user_id: uuid.UUID, move_id: uuid.UUID, db: Session) -> None:
    """Put a moved session back where the plan puts it.

    Args:
        user_id: The athlete.
        move_id: The move.
        db: Database session.

    Raises:
        NotFoundError: The athlete has no such move.
    """
    if not ts_crud.delete_move(user_id, move_id, db):
        raise core_exceptions.NotFoundError("Move not found")
    db.commit()
    invalidate(user_id)
    logger.debug("Session move cancelled", extra=core_logger.context(user_id=user_id))


def read_fatigue_rating(user_id: uuid.UUID, day: date, db: Session) -> ts_schema.FatigueRatingRead:
    """Return how tired the athlete felt on a day.

    Args:
        user_id: The athlete.
        day: The day.
        db: Database session.

    Returns:
        The rating, unrated at version 0 while the day was never rated.
    """
    return ts_crud.get_fatigue_rating(user_id, day, db)


def set_fatigue_rating(
    user_id: uuid.UUID, day: date, level: ts_schema.FatigueLevel, db: Session, *, if_match: str
) -> ts_schema.FatigueRatingRead:
    """Rate how tired the athlete felt on a day, or clear the day's rating, replacing the rating the client read.

    Args:
        user_id: The athlete.
        day: The day rated.
        level: The rating; null clears it.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved rating.

    Raises:
        PreconditionFailedError: The day's rating changed since the client read it.
    """
    with core_etag.refuse_stale_write(db, "fatigue rating", lambda: True, "The fatigue rating was not found"):
        saved = ts_crud.save_fatigue_rating(user_id, day, level, if_match, db)
        db.commit()
    invalidate(user_id)
    logger.info("Fatigue rating saved", extra=core_logger.context(user_id=user_id))
    return saved


def read_settings(user_id: uuid.UUID, db: Session) -> ts_schema.SettingsRead:
    """Return what the athlete told the module about themselves.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The settings, empty at version 0 until first saved.
    """
    return ts_crud.get_settings(user_id, db)


def set_settings(
    user_id: uuid.UUID, settings: ts_schema.Settings, db: Session, *, if_match: str
) -> ts_schema.SettingsRead:
    """Replace the settings the client read.

    Args:
        user_id: The athlete.
        settings: The settings.
        db: Database session.
        if_match: The version the client read.

    Returns:
        The saved settings.

    Raises:
        PreconditionFailedError: The settings changed since the client read them.
    """
    with core_etag.refuse_stale_write(db, "settings", lambda: True, "The settings were not found"):
        saved = ts_crud.save_settings(user_id, settings, if_match, db)
        db.commit()
    invalidate(user_id)
    logger.info("Training status settings saved", extra=core_logger.context(user_id=user_id))
    return saved


def set_race_flag(
    user_id: uuid.UUID, activity_id: uuid.UUID, flag: ts_schema.RaceFlag, db: Session, *, if_match: str
) -> ts_schema.RaceFlagResult:
    """Mark a run as a race or not, or let the engine decide, at the version of the run the client read.

    Args:
        user_id: The runner.
        activity_id: The run.
        flag: The race flag.
        db: Database session.
        if_match: The version of the run the client read.

    Returns:
        The flag as saved.

    Raises:
        NotFoundError: The user has no analysis of that run.
        PreconditionFailedError: The run's flags changed since the client read them.
    """
    with core_etag.refuse_stale_write(
        db,
        "activity analysis",
        lambda: ts_crud.analysis_exists(user_id, activity_id, db),
        "Activity analysis not found",
    ):
        version = ts_crud.update_race_flag(user_id, activity_id, flag.is_race, if_match, db)
        if version is None:
            raise core_exceptions.NotFoundError("Activity analysis not found")
        db.commit()
    invalidate(user_id)
    logger.info("Race flag saved", extra=core_logger.context(user_id=user_id, activity_id=activity_id))
    return ts_schema.RaceFlagResult(activity_id=activity_id, is_race=flag.is_race, version=version)


def set_effort_flag(
    user_id: uuid.UUID, activity_id: uuid.UUID, flag: ts_schema.EffortFlag, db: Session, *, if_match: str
) -> ts_schema.EffortFlagResult:
    """Keep a run out of the efforts that set the level, or take it back in, at the version of the run read.

    Args:
        user_id: The runner.
        activity_id: The run.
        flag: The effort flag.
        db: Database session.
        if_match: The version of the run the client read.

    Returns:
        The flag as saved.

    Raises:
        NotFoundError: The user has no analysis of that run.
        PreconditionFailedError: The run's flags changed since the client read them.
    """
    with core_etag.refuse_stale_write(
        db,
        "activity analysis",
        lambda: ts_crud.analysis_exists(user_id, activity_id, db),
        "Activity analysis not found",
    ):
        version = ts_crud.update_effort_flag(user_id, activity_id, flag.ignored, if_match, db)
        if version is None:
            raise core_exceptions.NotFoundError("Activity analysis not found")
        db.commit()
    invalidate(user_id)
    logger.info("Effort flag saved", extra=core_logger.context(user_id=user_id, activity_id=activity_id))
    return ts_schema.EffortFlagResult(activity_id=activity_id, ignored=flag.ignored, version=version)


def compute_status(
    activities: list[status.Activity],
    health: list[status.HealthDay],
    hr_max: float,
    hr_max_source: str,
    sex: str,
    today: date,
    easy_hr: float | None = None,
    history_step: int = 7,
    paused: frozenset[date] = frozenset(),
    preferred: dict[str, int] | None = None,
    moves: dict[str, date] | None = None,
    goal: suggest.Goal | None = None,
    *,
    strength_enabled: bool = True,
    strength_equipment: Collection[str] = (),
    strength_days: dict[str, int] | None = None,
    intent: suggest.StateOfMind = "normal",
    recorded_roles: dict[date, str] | None = None,
    runs_per_week: int | None = None,
    declared: Sequence[predict.Declaration] = (),
    recorded_goal_mains: dict[date, tuple[str, float]] | None = None,
    focus: suggest.Focus | None = None,
    kept_weeks: Mapping[date, Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[uuid.UUID, dict[str, Any]], dict[str, Any]]:
    """Compute everything shown for one day from loaded inputs alone, without database or clock.

    Args:
        activities: The analysed activities.
        health: The nights and fatigue ratings.
        hr_max: Maximum heart rate.
        hr_max_source: Where the maximum heart rate comes from.
        sex: ``female`` or ``male``.
        today: The day shown.
        easy_hr: Heart rate up to which talking stays easy, as the athlete gave it.
        history_step: Days between two points of the prediction and pace histories.
        paused: Days of the declared pauses.
        preferred: Weekday of each kind of session the athlete prefers.
        moves: Day each session was moved to this week.
        goal: The race aimed at, which moves the suggested weeks toward its date.
        strength_enabled: Whether strength sessions are suggested at all.
        strength_equipment: What the athlete has for strength work.
        strength_days: Weekday the athlete picked for strength session a or b.
        intent: The state of mind, which sets how far a usual week is raised.
        recorded_roles: The role the recorded suggestion gave each past day of the week.
        runs_per_week: The running days a week the athlete set; None follows their habits.
        declared: Times and speeds the athlete gave; one after today or older than two years is left out.
        recorded_goal_mains: Type and seconds of each past day's recorded goal main session of a specific week.
        focus: The quality the athlete chose to work on, None when no choice is running on ``today``.
        kept_weeks: What the planning reads of each suggestion kept, by day, as ``crud.get_kept_weeks`` gives it.

    Returns:
        The status body, the summary of each activity by id, and what the detail of one activity needs.
    """
    comp = status.StatusComputation(
        activities,
        health,
        hr_max,
        sex,
        today,
        easy_hr=easy_hr,
        paused=paused,
        hr_max_source=hr_max_source,
        declared_marathons=[date.fromordinal(d.day) for d in declared if d.marathon],
    )
    comp.compute_loads()
    series = comp.daily_series()
    first_ordinal, last_ordinal = comp.first_day.toordinal(), today.toordinal()

    level_efforts = comp.efforts()
    declared = [d for d in declared if 0 <= last_ordinal - d.day <= predict.DECLARED_MAX_AGE_DAYS]
    fast_days = suggest.fast_days(comp)
    history = predict.track_level(
        level_efforts, first_ordinal, last_ordinal, series["long"], series["daily"], declared, fast_days
    )
    current = history.days[-1]
    level = None if current.generic else current.level
    # Past days are shown as they stood then, not redrawn with what later races taught.
    known = predict.track_level_as_known(
        level_efforts, first_ordinal, last_ordinal, series["long"], series["daily"], declared, fast_days
    )
    weekly_km, _, longest_km = comp.training_summary()

    def blend(
        day_level: predict.DayLevel, levels: predict.LevelHistory, day: date
    ) -> tuple[predict.MarathonEstimate, dict[str, tuple[float, float]]]:
        """Marathon of a day, and what the training of that day lacks for the half and the marathon: (cost, sd)."""
        weekly_km, long_run, marathons_run, half_long = comp.marathon_training(day)
        estimate = predict.marathon(day_level, levels, weekly_km, long_run, marathons_run)
        return estimate, {"half": predict.half_preparation(weekly_km, half_long), "marathon": estimate.lack}

    marathon, lack = blend(current, history, today)

    # Times the athlete showed in confirmed races: (day level of the race, seconds, what the lack of training for
    # the distance cost that day). A race also shows each shorter standard distance at its average pace, since
    # that pace was held for longer.
    proven: dict[str, list[tuple[predict.DayLevel, float, float]]] = {}
    ran: dict[int, dict[str, float]] = {}  # times run over the standard distances, by day
    for a in activities:
        if a.sport != "running" or a.is_race is not True or a.ignored or a.minutes <= 0 or a.day > today:
            continue
        raced = predict.official_distance(a.distance)
        then = history.days[a.day.toordinal() - first_ordinal]
        lacked = blend(then, history, a.day)[1] if raced >= predict.RACE_DISTANCES["half"] else {}
        for name, metres in predict.RACE_DISTANCES.items():
            if metres <= raced:
                cost = lacked[name][0] if name in lacked else 0.0
                proven.setdefault(name, []).append((then, a.minutes * 60 * metres / raced, cost))
            if metres == raced:
                ran.setdefault(then.day, {})[name] = a.minutes * 60

    def predict_races(
        day_level: predict.DayLevel,
        estimate: predict.MarathonEstimate,
        lack: dict[str, tuple[float, float]],
        levels: predict.LevelHistory = history,
        aging: predict.DayLevel | None = None,
    ) -> dict[str, dict[str, float]]:
        """lack: what `blend` gives for the day; aging: the same day in the whole history, to age a time run."""
        aging = aging or day_level
        out = {}
        for name, metres in predict.RACE_DISTANCES.items():
            if name == "marathon":
                seconds, low, high = estimate.seconds, estimate.low, estimate.high
            else:
                seconds, low, high = predict.race_prediction(day_level, name, levels, *lack.get(name, (0.0, 0.0)))
            low, high = predict.shown_range(seconds, low, high)
            # The athlete cannot be worth less than a time they ran, so the range stops there on race day and
            # opens again little by little. For a half or a marathon, also with what the training has lost for it
            # since.
            for then, time_run, cost in proven.get(name, []):
                if then.day > day_level.day:
                    continue
                lacking = name in lack and then.day < day_level.day
                slack = max(0.0, lack[name][0] - cost) if lacking else 0.0
                spread = lack[name][1] if lacking else 0.0
                ceiling = predict.proven_time(time_run, then, aging, slack, spread, predict.SHOWN_Z)
                # Not when the estimate is slower than that: later races have then shown the athlete below it. What
                # the preparation lacks can also put a half or a marathon above the time run: for them the time is
                # compared without the opening of the range, which grows by the day and would switch the bound on a
                # day without a run.
                compared = predict.proven_time(time_run, then, aging, slack, spread, 0.0) if name in lack else ceiling
                if seconds <= compared * (1 + CEILING_TOLERANCE):
                    high = max(seconds, min(high, ceiling))
            out[name] = {"seconds": seconds, "low": low, "high": high, "pace": pace(seconds, metres)}
        return out

    races = predict_races(current, marathon, lack)
    # The race aimed at, when it runs another distance, goes to the plan alone: `predictions.races` keeps the four.
    planned_races: dict[str, dict[str, float]] = {} if level is None else races
    if level is not None and goal is not None and goal.kind == "road":
        seconds, low, high = predict.road_race(current, goal.distance_m, history, lack["half"], marathon)
        low, high = predict.shown_range(seconds, low, high)
        planned_races = {
            **races,
            "road": {"seconds": seconds, "low": low, "high": high, "pace": pace(seconds, goal.distance_m)},
        }
    shown_races: dict[str, dict[str, Any]] = races
    if level is None:
        shown_races = {name: dict.fromkeys(race) for name, race in races.items()}

    # What the eve's prediction was worth at each confirmed race, with only what was known that day.
    errors = []
    for a in activities:
        eve = a.day.toordinal() - 1
        if a.sport != "running" or a.is_race is not True or a.ignored or a.distance <= 0:
            continue
        if eve <= first_ordinal or a.day > today:
            continue
        distance = predict.official_distance(a.distance)
        day_level, levels = known[eve - first_ordinal]
        if day_level.generic:
            continue
        if distance == predict.RACE_DISTANCES["marathon"]:
            predicted = blend(day_level, levels, a.day - timedelta(days=1))[0].seconds
        elif distance == predict.RACE_DISTANCES["half"]:
            eve_lack = blend(day_level, levels, a.day - timedelta(days=1))[1]
            predicted = predict.race_prediction(day_level, "half", levels, *eve_lack["half"])[0]
        else:
            predicted = predict.race_time(day_level.level, distance, levels.gamma)
        errors.append(predicted / (a.minutes * 60) - 1)
    accuracy = {
        "races": len(errors),
        "mean_error": float(np.mean(np.abs(errors))) if errors else None,
        "too_slow": sum(1 for e in errors if e > 0),
    }

    # The marathon of a past day goes with the training of that day, as the card does today. Race days are
    # shown on top of the regular points, with the time that was run.
    shown = sorted({d.day for d in history.days[::history_step]} | set(ran) | {current.day})
    prediction_history = []
    for ordinal in shown:
        day_level, levels = known[ordinal - first_ordinal]
        if day_level.generic:
            continue
        day = date.fromordinal(ordinal)
        past, past_lack = blend(day_level, levels, day)
        entry: dict[str, Any] = {"day": day.isoformat(), "low": {}, "high": {}, "ran": ran.get(ordinal, {})}
        aging = history.days[ordinal - first_ordinal]
        for name, race in predict_races(day_level, past, past_lack, levels, aging).items():
            entry[name] = race["seconds"]
            entry["low"][name] = race["low"]
            entry["high"][name] = race["high"]
        prediction_history.append(entry)

    recovery = comp.recovery()
    thresholds = comp.thresholds(level)
    label = comp.label(series, history.days)
    band = status.BAND_Z

    days = [
        {
            "day": (comp.first_day + timedelta(days=i)).isoformat(),
            "load": round(float(series["daily"][i]), 1),
            "estimated": round(float(series["estimated"][i]), 1),
            "short": round(float(series["short"][i]) / status.recorded_share(i, status.SHORT_TAU), 2),
            "long": round(float(series["long"][i]) / share, 2),
            "long_low": round(max(0.0, float(series["long"][i] - band * series["long_sd"][i])) / share, 2),
            "long_high": round(float(series["long"][i] + band * series["long_sd"][i]) / share, 2),
        }
        for i in range(comp.n_days)
        # Averages of the days recorded so far, as the status reads them.
        for share in [status.recorded_share(i, status.LONG_TAU)]
    ]
    # Finished days only, as the status reads them.
    week, usual = comp.week_load(series["daily"])
    finished = series["daily"][:-1]
    previous = [float(finished[-7 * (k + 1) : -7 * k].sum()) for k in range(1, 5) if len(finished) >= 7 * (k + 1)]
    last_week = series["daily"][-7:]
    monotony = float(last_week.mean() / last_week.std()) if last_week.std() > 0 else None
    window = series["daily"][-28:].sum()

    runs = [a for a in activities if a.sport == "running"]
    recent_runs = [a for a in runs if (today - a.day).days < 7]
    spikes = []
    for a in recent_runs:
        before = [b.distance for b in runs if 0 < (a.day - b.day).days <= SPIKE_DAYS]
        if before and a.distance > SPIKE_RATIO * max(before):
            spikes.append(
                {
                    "activity_id": a.activity_id,
                    "day": a.day.isoformat(),
                    "distance": a.distance,
                    "previous_longest": max(before),
                }
            )

    observed = [
        status.sustained_max(a.hr_seconds)
        for a in activities
        if a.sport == "running" and a.hr_source == "strap" and a.hr_score > 0.98 and (today - a.day).days <= 730
    ]
    observed_max = max((bpm for bpm in observed if bpm), default=None)
    sources: dict[str, int] = {}
    methods: dict[str, int] = {}
    for a in activities:
        sources[a.hr_source] = sources.get(a.hr_source, 0) + 1
        methods[a.method] = methods.get(a.method, 0) + 1

    critical_speed = None if level is None else float(np.exp(level)) * predict.endurance_ratio(1800.0, history.gamma)

    def describe(a: status.Activity) -> dict[str, Any]:
        part = comp.split(a, thresholds, critical_speed)
        return {
            "activity_id": a.activity_id,
            "day": a.day.isoformat(),
            "name": a.name,
            "sport": a.sport,
            "sub_sport": a.sub_sport,
            "minutes": round(a.minutes, 1),
            "distance": round(a.distance),
            "ascent": round(a.ascent),
            "load": round(a.trimp, 1),
            "method": a.method,
            "uncertainty": a.uncertainty,
            "hr_source": a.hr_source,
            "hr_score": round(a.hr_score, 3),
            "speed_score": round(a.speed_score, 3),
            "flags": notable_flags(a),
            "hard": a.hard,
            "race": a.race,
            "is_race": a.is_race,
            "ignored": a.ignored,
            **{key: round(value, 1) for key, value in part.items()},
        }

    def sustained_pace(level: float, minutes: int, levels: predict.LevelHistory = history) -> float:
        return 1000.0 / (float(np.exp(level)) * predict.endurance_ratio(minutes * 60.0, levels.gamma))

    def pace_range(
        day_level: predict.DayLevel, minutes: int, levels: predict.LevelHistory = history
    ) -> tuple[float, float]:
        fast, slow = predict.profile_extras(day_level, minutes * 60.0, levels)
        pace_now = sustained_pace(day_level.level, minutes, levels)
        return predict.shown_range(
            pace_now, *predict.interval(pace_now, day_level.sd, day_level.sd_slow, fast, extra_slow=slow)
        )

    sustained: dict[str, dict[str, float | None]] = {}
    for minutes in (30, 60):
        if level is None:
            sustained[str(minutes)] = {"pace": None, "pace_low": None, "pace_high": None, "hr": None}
            continue
        low, high = pace_range(current, minutes)
        sustained[str(minutes)] = {
            "pace": sustained_pace(level, minutes),
            "pace_low": low,
            "pace_high": high,
            "hr": thresholds["lt2_hr"] - status.race_hr_offset(minutes),
        }
    sustained_history = []
    for d, levels in [*known[::history_step], known[-1]]:
        if d.generic:
            continue
        low, high = pace_range(d, 60, levels)
        sustained_history.append(
            {
                "day": date.fromordinal(d.day).isoformat(),
                "30": sustained_pace(d.level, 30, levels),
                "60": sustained_pace(d.level, 60, levels),
                "60_low": low,
                "60_high": high,
            }
        )

    ordered = sorted(activities, key=status.day_order, reverse=True)
    summaries: dict[uuid.UUID, dict[str, Any]] = {a.activity_id: describe(a) for a in activities}
    # `gather` stops on the eve of the day it is given: tomorrow, so that today counts.
    recent = suggest.gather(activities, summaries, today + timedelta(days=1), days=status.BALANCE_DAYS)
    held = [d.day.isoformat() for d in recent.values() if d.hard]
    context = {
        "critical_speed": critical_speed,
        "hr_max": hr_max,
        "levels": {d.day: d.level for d in [*history.days, current] if not d.generic},
    }
    index = comp.fitness_index()
    balance = comp.balance(thresholds, level, history.gamma)

    # The effort that currently sets the level, when it is a training session: races are listed anyway.
    by_id = {a.activity_id: a for a in activities}
    reference = None
    evidence = current.evidence
    best = evidence.best(history.gamma) if evidence and not evidence.race else None
    if evidence and best is not None and evidence.activity_id is not None and evidence.activity_id in by_id:
        _, seconds, speed = best
        reference = {
            **describe(by_id[evidence.activity_id]),
            "effort_seconds": seconds,
            "effort_pace": 1000.0 / speed,
        }
    key_sessions: list[dict[str, Any]] = []
    for effort in sorted(level_efforts, key=lambda e: e.day, reverse=True):
        best = effort.best(history.gamma)
        if effort.race or best is None or effort.activity_id is None or effort.activity_id not in by_id:
            continue
        if effort.day <= last_ordinal - status.KEY_SESSION_DAYS or len(key_sessions) == status.KEY_SESSION_MAX:
            break
        value, seconds, speed = best
        if value < current.level - status.KEY_SESSION_MARGIN:
            continue
        key_sessions.append(
            {
                "activity_id": effort.activity_id,
                "day": date.fromordinal(effort.day).isoformat(),
                "name": by_id[effort.activity_id].name,
                "effort_seconds": seconds,
                "effort_pace": 1000.0 / speed,
                "worth_5k": predict.race_time(value, predict.RACE_DISTANCES["5k"], history.gamma),
                "sets_level": effort is evidence,
            }
        )
    half_own = None if level is None else predict.race_time(level, predict.RACE_DISTANCES["half"], history.gamma)
    body = {
        "status": label,
        "athlete": {
            "hr_max": hr_max,
            "hr_max_source": hr_max_source,
            "hr_max_observed": observed_max,
            "hr_max_exceeded": observed_max is not None and observed_max > hr_max + HR_MAX_MARGIN,
            "hr_rest": thresholds["hr_rest"],
            "hr_rest_measured": thresholds["hr_rest_measured"],
        },
        "load": {
            "days": days,
            "week": week,
            "previous_weeks": previous,
            "previous_mean": usual,
            "monotony": monotony,
            "estimated_share_28d": float(series["estimated"][-28:].sum() / window) if window else 0.0,
            "long_run_spikes": spikes,
            "spike_rule": {"ratio": SPIKE_RATIO - 1, "days": SPIKE_DAYS},
            "weekly_km": weekly_km,
            "uncertainty": load.UNCERTAINTY,
        },
        "predictions": {
            "gamma": history.gamma,
            "gamma_personal": history.gamma_personal,
            "level_sd": current.sd,
            "reference_age_days": status.reference_age(history.days),
            "reference_fresh": (status.reference_age(history.days) or 0) <= status.REFERENCE_MAX_AGE
            and current.evidence_day is not None,
            "declared": current.declared,
            "level_known": level is not None,
            "accuracy": accuracy,
            "evidence_day": date.fromordinal(current.evidence_day).isoformat() if current.evidence_day else None,
            "reference": reference,
            "key_sessions": key_sessions,
            "ignored": [describe(a) for a in ordered if a.ignored],
            "standard_tolerance": predict.STANDARD_TOLERANCE,
            "races": shown_races,
            "marathon": {
                "supported": marathon.supported,
                "readiness": marathon.readiness,
                "cost": marathon.cost,
                "experience": marathon.experience,
                "marathons_run": marathon.marathons_run,
                "parts": {} if level is None else marathon.parts,
                "weekly_km": weekly_km,
                "longest_run_km": longest_km,
            },
            "half": {"cost": lack["half"][0], "parts": {} if half_own is None else {"own": half_own}},
            "history": prediction_history,
        },
        "fitness": {
            "thresholds": sustained,
            "threshold_history": sustained_history,
            "fraction": status.INDEX_FRACTION,
            "index_hr": thresholds["hr_rest"] + status.INDEX_FRACTION * (hr_max - thresholds["hr_rest"]),
            "verdict": status.level_verdict(history.days),
            "index": [
                {
                    "day": point["day"].isoformat(),
                    "pace": 1000.0 / point["speed"],
                    "pace_low": 1000.0 / (point["speed"] + band * point["sd"]),
                    "pace_high": 1000.0 / max(point["speed"] - band * point["sd"], 0.5),
                    "runs": point["runs"],
                }
                for point in index
            ],
            "index_ended": status.index_ended(index, today),
        },
        "balance": balance,
        "intensity": {
            "thresholds": thresholds,
            "four_weeks": comp.intensity(thresholds, 4),
            "twelve_weeks": comp.intensity(thresholds, 12),
            "usual": comp.usual_intensity(thresholds),
            "session_days": {"count": len(held), "last_day": max(held, default=None)},
        },
        "recovery": recovery,
        "quality": {
            "hr_sources": sources,
            "load_methods": methods,
            "short_gap_seconds": load.SHORT_GAP_S,
            "max_invalid_share": efforts.MAX_INVALID_SHARE,
            "steep_grade": efforts.STEEP_GRADE,
        },
        "races": [describe(a) for a in ordered if a.race][:40],
        "activities": [describe(a) for a in ordered[:60]],
    }
    week_start = suggest.monday(today)
    usual_easy = suggest.usual_easy_pace(suggest.gather(activities, summaries, week_start, days=56), week_start)
    # Beside the suggestion, never in it: `record_suggestion` keeps the whole suggestion every day.
    body["suggestion"], body["planning"] = suggest.build(
        comp,
        activities,
        summaries,
        sustained["30"]["pace"],
        sustained["60"]["pace"],
        history.gamma,
        today,
        paused,
        preferred,
        moves,
        goal,
        planned_races,
        level=level,
        strength_enabled=strength_enabled,
        strength_equipment=strength_equipment,
        strength_days=strength_days,
        long_marathon_band=None
        if level is None
        else (races["marathon"]["pace"], pace(marathon.parts["own"], predict.RACE_DISTANCES["marathon"])),
        intent=intent,
        long_end_strong=predict.long_end_strong(history, today.toordinal()),
        recorded_roles=recorded_roles,
        runs_per_week=runs_per_week,
        recorded_goal_mains=recorded_goal_mains,
        level_known=level is not None,
        endurance=comp.endurance_paces(index, level, usual_easy),
        focus=focus,
        kept_weeks=kept_weeks,
    )
    return body, summaries, context


def _each_athlete(work: Callable[[uuid.UUID], None], failure: str) -> None:
    """Do a piece of work for every user with activities, one page of users at a time.

    Args:
        work: The work for one user.
        failure: Warning logged with the user and the error when the user's data fails the work.
    """
    after_id: uuid.UUID | None = None
    while True:
        with SessionLocal() as db:
            user_ids = activity_integration.list_user_ids_with_activities(after_id, USER_PAGE, db)
        for user_id in user_ids:
            try:
                work(user_id)
            except DATA_ERRORS as err:
                logger.warning(failure, user_id, err, exc_info=err)
        if len(user_ids) < USER_PAGE:
            return
        after_id = user_ids[-1]


def _prepare(user_id: uuid.UUID) -> None:
    analyse_pending(user_id)
    with SessionLocal() as db:
        get_status(user_id, db)


def refresh_all() -> None:
    """Analyse new activities and prepare the status of every user, so the page is ready when opened."""
    _each_athlete(_prepare, "Training status: status of user %s not prepared: %s")


def record_suggestion(user_id: uuid.UUID, db: Session) -> None:
    """Keep the suggestion of the day of a user, as the page shows it, until a run is recorded that day.

    Args:
        user_id: The athlete.
        db: Database session.
    """
    suggestion = get_status(user_id, db).get("suggestion")
    if suggestion is None:
        return
    # Not `done_today`: any sport sets it, and a morning ride would keep the suggestion from before the day's run.
    if suggestion["days"][0]["is_done"]:
        return
    shown = ts_schema.Suggestion.model_validate(suggestion)
    ts_crud.save_suggestion(user_id, shown.day, shown.model_dump(mode="json", by_alias=True, exclude_unset=True), db)
    db.commit()
    logger.debug("Suggestion of the day recorded", extra=core_logger.context(user_id=user_id))


def _record(user_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        record_suggestion(user_id, db)


def record_suggestions() -> None:
    """Keep the suggestion of the day of every user."""
    _each_athlete(_record, "Training status: suggestion of user %s not recorded: %s")


def get_status(user_id: uuid.UUID, db: Session) -> dict[str, Any]:
    """Return the training status of a user, built again only when its inputs changed.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The status, as ``TrainingStatus`` describes it.
    """
    analysed = ts_crud.get_analysis_stamp(user_id, db)
    nights = health_sleep_integration.count_health_sleep_nights(user_id, db)
    # Garmin corrects a night after creating it, so the recent values are part of the key, not only the count.
    recent = [
        (night.date, night.total_sleep_seconds, night.resting_heart_rate, night.avg_overnight_hrv)
        for night in health_sleep_integration.list_health_sleep_nights(user_id, RECENT_NIGHTS, db)
    ]
    sleep_key = (nights, zlib.crc32(repr(recent).encode()))
    ratings = ts_crud.get_fatigue_stamp(user_id, db)
    races = ts_crud.count_race_flags(user_id, db)
    settings = ts_crud.get_settings_version(user_id, db)
    user = users_integration.require_user(user_id, db)
    profile = (user.max_heart_rate, user.birthdate, str(user.gender))
    pauses = tuple((p.first_day, p.last_day) for p in ts_crud.get_pauses(user_id, db))
    plan = (
        ts_crud.get_session_days(user_id, db).version,
        ts_crud.get_strength_settings(user_id, db).version,
        tuple((m.role, m.day) for m in ts_crud.get_moves(user_id, suggest.monday(date.today()), db)),
        ts_crud.get_goal(user_id, db).version,
        ts_crud.get_intent(user_id, db).version,
        ts_crud.get_declared_level(user_id, db).version,
        ts_crud.get_focus(user_id, date.today(), db).version,
    )
    key = (analysed, sleep_key, ratings, races, settings, pauses, plan, date.today(), user_id in _running, profile)
    with _lock:
        building = _building.setdefault(user_id, threading.Lock())
    # The page and the scheduler may ask at the same time: build once, the other waits for it.
    with building:
        cached = _cache.get(user_id)
        if cached and cached[0] == key and not pending_ids(user_id, db):
            return cached[1]
        result = build_status(user_id, db)
        _cache[user_id] = (key, result)
    return result


def week_calendar(user_id: uuid.UUID, db: Session) -> str:
    """Return the sessions a user has left to do from today to Sunday as an iCalendar file, and audit the download.

    Args:
        user_id: The athlete.
        db: Database session.

    Returns:
        The file.

    Raises:
        NotFoundError: When nothing is suggested, or nothing is left to do this week.
    """
    suggestion = get_status(user_id, db).get("suggestion")
    if not suggestion:
        raise core_exceptions.NotFoundError("No session suggested this week")
    language = users_integration.require_user(user_id, db).preferred_language
    entries = ts_calendar_utils.week_entries(suggestion, language)
    if not entries:
        raise core_exceptions.NotFoundError("No session left to do this week")
    name = core_i18n.t("title", language, "training_status")
    calendar = ts_calendar_utils.render(entries, user_id, datetime.now(UTC), name)
    jasil_audit.stage(
        db,
        ts_audit_actions.WEEK_CALENDAR_DOWNLOAD,
        target_type="user",
        target_id=str(user_id),
        target_owner_id=str(user_id),
    )
    db.commit()
    logger.info("Week calendar downloaded", extra=core_logger.context(user_id=user_id, sessions=len(entries)))
    return calendar


def invalidate(user_id: uuid.UUID) -> None:
    """Drop the cached status of a user, so that the next read builds it again.

    Args:
        user_id: The athlete.
    """
    _cache.pop(user_id, None)


def search_runs(
    user_id: uuid.UUID,
    db: Session,
    *,
    page_number: int,
    num_records: int,
    name_contains: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> core_pagination.Page[ts_schema.ActivitySummary]:
    """Return one page of the analysed runs, newest first, so that an old race can be found and marked.

    Args:
        user_id: Owner user ID.
        db: Database session.
        page_number: Page number (1-indexed).
        num_records: Records per page.
        name_contains: Keep only runs whose name contains this text, whatever its case.
        start_date: Keep only runs on this day or later.
        end_date: Keep only runs on this day or earlier.

    Returns:
        The runs on the page. ``total`` counts every run matching the filters; runs of one day are ordered by
        activity ID.
    """
    get_status(user_id, db)
    needle = (name_contains or "").lower()
    first = start_date.isoformat() if start_date else ""
    last = end_date.isoformat() if end_date else "9999-12-31"
    runs = sorted(
        (
            s
            for s in _summaries.get(user_id, {}).values()
            if s["sport"] == "running" and needle in s["name"].lower() and first <= s["day"] <= last
        ),
        key=lambda s: (s["day"], str(s["activity_id"])),
        reverse=True,
    )
    offset = (page_number - 1) * num_records
    items = [ts_schema.ActivitySummary.model_validate(s) for s in runs[offset : offset + num_records]]
    return core_pagination.Page[ts_schema.ActivitySummary].build(items, len(runs), page_number, num_records)


def read_past_week(user_id: uuid.UUID, start: date, db: Session) -> ts_schema.PastWeek:
    """Return a week before this one: each day as recorded and as suggested, and the week beside its Monday.

    Args:
        user_id: The athlete.
        start: Monday of the week.
        db: Database session.

    Returns:
        The week.

    Raises:
        NotFoundError: The week is this one or a later one, or comes before the athlete's first activity.
        ValidationError: A suggestion kept that week no longer reads as the schema says.
    """
    get_status(user_id, db)
    context = _context.get(user_id, {})
    activities = context.get("activities", [])
    first = suggest.monday(min((a.day for a in activities), default=date.today()))
    if not first <= start < suggest.monday(date.today()):
        raise core_exceptions.NotFoundError("Week not found")
    kept = ts_crud.get_suggestions(user_id, start, start + timedelta(days=6), db)
    paused = _paused_days(ts_crud.get_pauses(user_id, db), activities, date.today())
    return past_week_of(start, first, context, kept, paused)


def past_week_of(
    start: date,
    first: date,
    context: dict[str, Any],
    kept: dict[date, dict[str, Any]],
    paused: frozenset[date],
) -> ts_schema.PastWeek:
    """Return a finished week, from what was already read.

    Args:
        start: Monday of the week.
        first: Monday of the week of the athlete's first activity.
        context: What the status was built from.
        kept: The suggestions kept, by day, over the week at least.
        paused: Days of the declared pauses.

    Returns:
        The week.

    Raises:
        ValidationError: A suggestion kept that week no longer reads as the schema says.
    """
    activities = context.get("activities", [])
    end = start + timedelta(days=7)
    # The same reading of a day as the week in progress, so that a session counts alike in both.
    done = suggest.gather(activities, context["summaries"], end, days=7)
    ran = [done.get(day) or suggest.Day(day) for day in (start + timedelta(days=i) for i in range(7))]
    days = []
    week = None
    for d in ran:
        day = d.day
        row = kept.get(day)
        planned = None
        if row is not None:
            planned = ts_schema.SuggestedDay.model_validate(row["days"][0])
            figures = ts_schema.SuggestionWeek.model_validate(row["week"])
            # The review reads every day of the Monday row, not only the first.
            if day == start:
                for suggested in row["days"][1:]:
                    ts_schema.SuggestedDay.model_validate(suggested)
            # A pause keeps only the start of the week: what the week aimed at is the last suggestion before it.
            if planned.kind != "pause":
                week = ts_schema.PastWeekFigures.model_validate(
                    figures.model_dump(include=set(ts_schema.PastWeekFigures.model_fields), exclude_unset=True)
                )
        days.append(
            ts_schema.PastWeekDay(
                date=day,
                done=ts_schema.SuggestionDoneDay.model_validate(suggest.done_day(d)),
                planned=planned,
            )
        )
    review = past_week.review(kept.get(start), ran, paused)
    return ts_schema.PastWeek(
        start_date=start,
        previous_start_date=start - timedelta(days=7) if start > first else None,
        days=days,
        week=week,
        review=None if review is None else ts_schema.PastWeekReview.model_validate(review),
    )


def read_block(user_id: uuid.UUID, start: date, db: Session) -> ts_schema.Block:
    """Return a block of four weeks: its finished weeks, and each session run in it until today in one line.

    Args:
        user_id: The athlete.
        start: First Monday of the block.
        db: Database session.

    Returns:
        The block.

    Raises:
        NotFoundError: The Monday does not open a block, the block starts after today, or a past block kept no
            suggestion.
        ValidationError: A suggestion kept in a finished week, or for the day of a run that gives repetitions, no
            longer reads as the schema says.
    """
    get_status(user_id, db)
    context = _context.get(user_id, {})
    activities = context.get("activities", [])
    today = date.today()
    first, last = block.bounds(start)
    if not block.opens(start) or start > today:
        raise core_exceptions.NotFoundError("Block not found")
    kept = ts_crud.get_suggestions(user_id, first, last, db)
    if not kept and last < today:
        raise core_exceptions.NotFoundError("Block not found")
    paused = _paused_days(ts_crud.get_pauses(user_id, db), activities, today)
    first_week = suggest.monday(min((a.day for a in activities), default=today))
    this_week = suggest.monday(today)
    mondays = [start + timedelta(weeks=i) for i in range(suggest.BLOCK_WEEKS)]
    weeks = [
        past_week_of(monday, first_week, context, kept, paused)
        for monday in mondays
        if first_week <= monday < this_week
    ]
    runs = [a for a in activities if a.sport == "running" and start <= a.day <= min(last, today)]
    return ts_schema.Block.model_validate(
        {
            "start_date": first,
            "end_date": last,
            "block": block.name(start, kept.values()),
            "weeks": weeks,
            "sessions": _block_sessions(user_id, runs, kept, db),
        }
    )


#: The longest range of sessions read at once: `_block_sessions` reads the laps of every run in the range before a page
#: is cut, and the screen asks for one block at a time.
SESSIONS_MAX_WEEKS = 26


def read_sessions(
    user_id: uuid.UUID, start: date, end: date, db: Session, *, page_number: int, num_records: int
) -> ts_schema.RunSessionPage:
    """Return one page of the sessions run from one day to another, until today, oldest first.

    Args:
        user_id: The athlete.
        start: First day, included.
        end: Last day, included.
        db: Database session.
        page_number: Page number (1-indexed).
        num_records: Records per page.

    Returns:
        The sessions on the page; ``total`` counts every session of the range.

    Raises:
        ValidationError: A suggestion kept in the range no longer reads as the schema says.
    """
    get_status(user_id, db)
    context = _context.get(user_id, {})
    activities = context.get("activities", [])
    last = min(end, date.today())
    lines: list[ts_schema.RepetitionSession | ts_schema.HardDaySession] = []
    if start <= last:
        kept = ts_crud.get_suggestions(user_id, start, last, db)
        runs = [a for a in activities if a.sport == "running" and start <= a.day <= last]
        before = last + timedelta(days=1)
        days = suggest.gather(activities, context.get("summaries", {}), before, (before - start).days)
        planned = {day: ts_schema.SuggestedDay.model_validate(row["days"][0]).kind for day, row in kept.items()}
        lines = session_lines(_block_sessions(user_id, runs, kept, db), days, planned)
    offset = (page_number - 1) * num_records
    return ts_schema.RunSessionPage.build(lines[offset : offset + num_records], len(lines), page_number, num_records)


def session_lines(
    read: list[dict[str, Any]], days: Mapping[date, suggest.Day], planned: Mapping[date, str]
) -> list[ts_schema.RepetitionSession | ts_schema.HardDaySession]:
    """Return the runs read in one line beside the other days that count as a session, by day.

    Args:
        read: The runs that give repetitions, as `_block_sessions` gives them.
        days: What was recorded on each day.
        planned: The kind of the day kept for each day that kept a suggestion.

    Returns:
        The sessions, by day; the runs of one day keep their order.
    """
    on = {session["date"] for session in read}
    lines: list[ts_schema.RepetitionSession | ts_schema.HardDaySession] = [
        ts_schema.RepetitionSession.model_validate({**session, "kind": "repetitions"}) for session in read
    ]
    for day, d in days.items():
        if day in on or not d.hard or d.activity_id is None:
            continue
        if planned.get(day) in ("long", "race"):
            continue
        done = suggest.done_day(d)
        lines.append(
            ts_schema.HardDaySession(
                kind="hard_day",
                activity_id=d.activity_id,
                date=day,
                duration_minutes=done["minutes"],
                distance_km=done["km"],
            )
        )
    return sorted(lines, key=lambda line: line.date)


def _block_sessions(
    user_id: uuid.UUID, runs: list[status.Activity], kept: dict[date, dict[str, Any]], db: Session
) -> list[dict[str, Any]]:
    """Return the runs of a block read in one line, those with repetitions only, by day then by start.

    Args:
        user_id: The athlete.
        runs: Its runs, from the status built for them.
        kept: The suggestions kept over the block, by day, as `ts_crud.get_suggestions` gives them.
        db: Database session.

    Returns:
        The lines, as `block_session` gives them.

    Raises:
        ValidationError: The suggestion kept for the day of a run that gives repetitions no longer reads as the
            schema says.
    """
    grouped = activity_laps_integration.list_laps_for_activities_derivation([a.activity_id for a in runs], db)
    found = []
    for run in runs:
        rows = grouped[run.activity_id]
        measures = [_watch(lap) for lap in rows]
        reading = _held(rows, measures)
        if reading is None:
            continue
        correction = activity_track_integration.get_correction(run.activity_id, db)
        if correction is not None:
            # The live lock, as the analysis page reads it: the lock kept by the last analysis may be behind.
            activity = activity_integration.get_owned_activity_for_analysis(run.activity_id, user_id, db)
            loaded = None if activity is None else load_track(activity, fit_index(), db)
            if loaded is not None:
                measures = [(metres, seconds) for _, _, metres, seconds in lap_spans(loaded, correction, rows)]
                reading = _held(rows, measures)
        if reading is None:
            continue
        climbs = [
            block.Climb(lap.intensity, metres, lap.total_ascent)
            for lap, (metres, _) in zip(rows, measures, strict=True)
        ]
        line = block.line(reading, block.uphill(climbs))
        quality = kept_quality(kept.get(run.day))
        session_type = quality[1].type if quality is not None and held.beside(quality[1], reading) else None
        found.append((run.day, rows[0].start_time, block_session(run.activity_id, run.day, line, session_type)))
    return [session for _, _, session in sorted(found, key=lambda item: item[:2])]


def block_session(
    activity_id: Any, day: date, line: block.Line, session_type: ts_schema.SessionType | None
) -> dict[str, Any]:
    """Return a session of a block as the block page sends it.

    Args:
        activity_id: The run.
        day: Its local day.
        line: The session in one line.
        session_type: Kind of the quality session kept for its day, None unless the run followed it.

    Returns:
        The session.
    """
    return {
        "activity_id": activity_id,
        "date": day,
        "repetitions": line.repetitions,
        "shortest_seconds": line.shortest,
        "longest_seconds": line.longest,
        "work_seconds": line.seconds,
        "work_metres": line.metres,
        "max_bpm": line.max_bpm,
        "type": session_type,
    }


def activity_detail(user_id: uuid.UUID, activity_id: uuid.UUID, db: Session) -> dict[str, Any] | None:
    """What one activity contributed, with each stretch run faster than the 30-minute speed."""
    get_status(user_id, db)
    summary = _summaries.get(user_id, {}).get(activity_id)
    activity = activity_integration.get_owned_activity_for_analysis(activity_id, user_id, db)
    if summary is None or activity is None:
        return None
    context = _context[user_id]
    out = {
        **summary,
        "critical_pace": None if context["critical_speed"] is None else 1000.0 / context["critical_speed"],
        "fast_min_seconds": analysis.FAST_MIN_SECONDS,
        "bouts": [],
        "session": None,
    }
    loaded = load_track(activity, fit_index(), db)
    if loaded is not None and loaded.is_run:
        if context["critical_speed"] is not None:
            out["bouts"] = finite(analysis.fast_bouts(loaded, context["hr_max"], context["critical_speed"]))
        out["session"] = held_session(user_id, activity, loaded, date.fromisoformat(summary["day"]), db)
    return out


def held_session(
    user_id: uuid.UUID,
    activity: activity_contracts.ActivityAnalysisRef,
    loaded: track.Track,
    day: date,
    db: Session,
) -> dict[str, Any] | None:
    """Return the quality session kept for the day of a run beside what was held on its laps.

    Args:
        user_id: The athlete.
        activity: The run.
        loaded: Its recording, as `load_track` gave it.
        day: Its local day.
        db: Database session.

    Returns:
        The session beside what was held, or None when no quality session was kept for the day or the laps do not
        give it.

    Raises:
        ValidationError: The suggestion kept for the day no longer reads as the schema says.
    """
    quality = kept_quality(ts_crud.get_suggestions(user_id, day, day, db).get(day))
    if quality is None:
        return None
    planned, session = quality
    rows = activity_laps_integration.list_laps_for_derivation(activity.id, db)
    spans = lap_spans(loaded, activity_track_integration.get_correction(activity.id, db), rows)
    reading = _held(rows, [(metres, seconds) for _, _, metres, seconds in spans])
    if reading is None or not held.beside(session, reading):
        return None
    return held_block(planned, reading)


def kept_quality(
    row: dict[str, Any] | None,
) -> tuple[ts_schema.SuggestedDay, ts_schema.SuggestedSession] | None:
    """Return the quality day kept in a suggestion and its session; a run follows it when `held.beside` says so.

    Args:
        row: The suggestion kept for a day, as the route sent it; None when none was kept.

    Returns:
        The day and its session, or None when no quality session was kept for the day.

    Raises:
        ValidationError: The suggestion no longer reads as the schema says.
    """
    if row is None:
        return None
    planned = ts_schema.SuggestedDay.model_validate(row["days"][0])
    # A long run with blocks carries a session too, and the watch labels its head and tail like repetitions.
    if planned.kind != "quality" or planned.session is None:
        return None
    return planned, planned.session


def held_block(planned: ts_schema.SuggestedDay, reading: held.Held) -> dict[str, Any]:
    """Return a session kept for a day and what was held, as the activity page sends them.

    Args:
        planned: The day kept, a quality one.
        reading: What was held.

    Returns:
        The block of the response.
    """
    return {
        "planned": planned.model_dump(mode="json", by_alias=True, exclude_unset=True),
        "warmup_seconds": reading.warmup_seconds,
        "cooldown_seconds": reading.cooldown_seconds,
        "repetitions": [rep._asdict() for rep in reading.repetitions],
        "recoveries": [recovery._asdict() for recovery in reading.recoveries],
    }


def lap_flat_speeds(
    activity: activity_contracts.ActivityAnalysisRef,
    rows: Sequence[activity_laps_contracts.ActivityLapRef],
    db: Session,
) -> dict[str, float | None]:
    """Return the flat-equivalent speed of each lap of an activity; a lap on a laid track part uses its distance.

    Args:
        activity: The activity.
        rows: Its laps.
        db: Database session.

    Returns:
        The speed of each lap by lap id, in metres per second, or None when unknown; empty without a recording.
    """
    loaded = load_track(activity, fit_index(), db)
    if loaded is None:
        return {}
    bounds = lap_spans(loaded, activity_track_integration.get_correction(activity.id, db), rows)
    return {str(lap.id): speed for lap, speed in zip(rows, laps.flat_speeds(loaded, bounds), strict=True)}


def lap_spans(
    loaded: track.Track,
    correction: activity_track_contracts.TrackCorrection | None,
    rows: Sequence[activity_laps_contracts.ActivityLapRef],
) -> list[tuple[int, int, float, float]]:
    """Return where each lap lies in a recording, with its distance and its timed duration.

    Args:
        loaded: The recording, its part on a track already laid on the lane by `load_track`.
        correction: Its track lock, if any.
        rows: Its laps.

    Returns:
        First second, last second (excluded), metres and timed seconds of each lap; a lap that crosses the part on
        the track takes the distance laid on the lane, any other the watch's.
    """
    origin = loaded.start.astimezone(UTC)
    out = []
    for lap in rows:
        start = int((lap.start_time.astimezone(UTC) - origin).total_seconds())
        distance, seconds = _watch(lap)
        end = start + int(float(lap.total_elapsed_time or seconds))
        if correction is not None and track_overlaps(correction, origin, start, end):
            covered = loaded.dist[max(start, 0) : min(end, loaded.n)]
            covered = covered[~np.isnan(covered)]
            distance = float(covered[-1] - covered[0]) if len(covered) > 1 else distance
        out.append((start, end, distance, seconds))
    return out


def _watch(lap: activity_laps_contracts.ActivityLapRef) -> tuple[float, float]:
    """Metres and timed seconds of a lap, as the watch recorded them."""
    return float(lap.total_distance or 0), float(lap.total_timer_time or lap.total_elapsed_time or 0)


def _held(
    rows: Sequence[activity_laps_contracts.ActivityLapRef], measures: Sequence[tuple[float, float]]
) -> held.Held | None:
    """What was held on the laps of a run, each lap at the metres and seconds given for it."""
    return held.read(
        [
            held.Lap(lap.intensity, seconds, metres, lap.max_heart_rate)
            for lap, (metres, seconds) in zip(rows, measures, strict=True)
        ]
    )


def track_overlaps(
    correction: activity_track_contracts.TrackCorrection, origin: datetime, start: int, end: int
) -> bool:
    """Whether seconds ``start`` to ``end`` of a recording that began at ``origin`` cross its part on the track."""
    first = (correction.started_at - origin).total_seconds()
    last = (correction.ended_at - origin).total_seconds()
    return start < last and end > first


def lap_labels(user_id: uuid.UUID, activity_id: uuid.UUID, db: Session) -> dict[str, Any] | None:
    """For a run the watch did not split into steps: the laps run fast for the level of that day."""
    get_status(user_id, db)
    activity = activity_integration.get_owned_activity_for_analysis(activity_id, user_id, db)
    row = ts_crud.get_analysis(user_id, activity_id, db)
    if activity is None or row is None:
        return None
    out: dict[str, Any] = {"fast_pace": None, "laps": []}
    level = _context.get(user_id, {}).get("levels", {}).get(row.day.toordinal())
    if row.sport != "running" or level is None:
        return out
    rows = activity_laps_integration.list_laps_for_derivation(activity_id, db)
    if not rows or any(lap.intensity for lap in rows):
        return out
    details = row.details or {}
    speeds = details.get("lap_speeds") or {}
    if any(str(lap.id) not in speeds for lap in rows):
        # Needs the whole recording, so it is worked out on first view and kept.
        speeds = finite(lap_flat_speeds(activity, rows, db))
        ts_crud.save_lap_speeds(user_id, activity_id, speeds, db)
        db.commit()
        logger.debug("Lap speeds saved", extra=core_logger.context(user_id=user_id, activity_id=activity_id))
    hour_speed = float(np.exp(level))
    out["fast_pace"] = 1000.0 / (laps.FAST_SHARE * hour_speed)
    for lap in rows:
        speed = speeds.get(str(lap.id))
        out["laps"].append(
            {
                "lap_id": lap.id,
                "flat_pace": 1000.0 / speed if speed else None,
                "fast": laps.is_fast(speed, float(lap.total_distance or 0), hour_speed),
            }
        )
    return out
