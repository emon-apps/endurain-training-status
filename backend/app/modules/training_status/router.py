"""Routes of the training status: the status itself, fatigue, settings, pauses, the week plan and run flags."""

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response, Security, status
from fastapi.exceptions import RequestValidationError

import core.cache_control as core_cache_control
import core.date_range as core_date_range
import core.dependencies as core_dependencies
import core.etag as core_etag
import core.openapi_contract as core_openapi_contract
import core.pagination as core_pagination
import core.rate_limit as core_rate_limit
import modules.auth.dependencies as auth_dependencies
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service

router = APIRouter()


@router.get(
    "",
    response_model=ts_schema.TrainingStatus,
    response_model_exclude_unset=True,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_training_status(
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """Training status of the authenticated user. Activities not analysed yet are processed in the background."""
    result = ts_service.get_status(token_user_id, db)
    if result["activities_pending"]:
        background_tasks.add_task(ts_service.analyse_pending, token_user_id)
    return result


@router.get(
    "/weeks/{start_date}",
    response_model=ts_schema.PastWeek,
    response_model_exclude_unset=True,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_past_week(
    start_date: ts_schema.WeekStart,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.PastWeek:
    """A week before this one, from its Monday: what was recorded each day beside what was suggested that day.

    A day other than a Monday is 422; this week, a later one and one before the first activity are 404.
    """
    return ts_service.read_past_week(token_user_id, start_date, db)


@router.get(
    "/week/calendar",
    response_class=Response,
    responses={
        **core_openapi_contract.binary_response(
            "text/calendar",
            description="The sessions left to do from today to Sunday, one all-day event each.",
            headers=core_openapi_contract.NO_STORE_RESPONSE_HEADERS,
        ),
        404: {"description": "Nothing is suggested, or nothing is left to do this week."},
    },
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.SENSITIVE)
def download_week_calendar(
    request: Request,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> Response:
    """Download the runs and strength sessions left to do from today to Sunday, as an iCalendar file.

    Each session is an all-day event on its day, named as the app names it, its figures in the description. A
    day already run, a rest, pause or race day and an optional day are left out. 404 when nothing is suggested or
    nothing is left to do this week.
    """
    calendar = ts_service.week_calendar(token_user_id, db)
    return Response(
        content=calendar,
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="week.ics"', **core_cache_control.NO_STORE_HEADERS},
    )


@router.get(
    "/blocks/{start_date}",
    response_model=ts_schema.Block,
    response_model_exclude_unset=True,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_block(
    start_date: ts_schema.WeekStart,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.Block:
    """A block of four weeks, from its first Monday: its finished weeks, and each session run in it in one line.

    A day other than a Monday is 422; a Monday that does not open a block, a block to come and a past block without
    any suggestion kept are 404.
    """
    return ts_service.read_block(token_user_id, start_date, db)


@router.get(
    "/sessions",
    response_model=ts_schema.RunSessionPage,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def search_sessions(
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    page: core_pagination.ListPage,
    start_date: Annotated[
        core_date_range.WindowDate, Query(description="First day to include (inclusive, `YYYY-MM-DD`).")
    ],
    end_date: Annotated[
        core_date_range.WindowDate, Query(description="Last day to include (inclusive, `YYYY-MM-DD`).")
    ],
) -> ts_schema.RunSessionPage:
    """One page of the sessions run from one day to another until today, oldest first, over at most 26 weeks.

    A run that gives repetitions is read in one line; another day that counts as a session gives its duration and
    distance, unless the day kept a long run or a race.
    """
    core_date_range.refuse_reversed_range(start_date, end_date)
    if end_date - start_date >= timedelta(weeks=ts_service.SESSIONS_MAX_WEEKS):
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("query", "end_date"),
                    "msg": f"the range must not exceed {ts_service.SESSIONS_MAX_WEEKS} weeks",
                    "input": end_date.isoformat(),
                }
            ]
        )
    return ts_service.read_sessions(
        token_user_id, start_date, end_date, db, page_number=page.page_number, num_records=page.num_records
    )


@router.get(
    "/fatigue/{day}",
    response_model=ts_schema.FatigueRatingRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:read"])],
)
def read_fatigue_rating(
    day: date,
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.FatigueRatingRead:
    """How tired the athlete felt on a day, with its ETag. No rating and version 0 while the day was never rated."""
    rating = ts_service.read_fatigue_rating(token_user_id, day, db)
    core_etag.set_etag(response, rating.version)
    return rating


@router.put(
    "/fatigue/{day}",
    response_model=ts_schema.FatigueRatingRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_fatigue_rating(
    request: Request,
    response: Response,
    day: date,
    payload: ts_schema.FatigueLevel,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.FatigueRatingRead:
    """Rate how tired the athlete felt on a day, or clear the rating with null."""
    rating = ts_service.set_fatigue_rating(token_user_id, day, payload, db, if_match=if_match)
    core_etag.set_etag(response, rating.version)
    return rating


@router.post(
    "/pauses",
    status_code=status.HTTP_201_CREATED,
    response_model=ts_schema.Pause,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def create_pause(
    request: Request,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.Pause:
    """Declare a pause from today: injury, illness or holidays.

    No run is suggested and the status does not count the days off as a loss of form. The pause ends by hand or
    on the eve of the next run. 409 while one lasts.
    """
    return ts_service.start_pause(token_user_id, db)


@router.post(
    "/pauses/{pause_id}/end",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def end_pause(
    request: Request,
    pause_id: core_dependencies.UuidId,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> None:
    """End a pause yesterday, so that today's run is suggested again. A pause declared today is removed."""
    ts_service.end_pause(token_user_id, pause_id, db)


@router.get(
    "/session-days",
    response_model=ts_schema.SessionDaysRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_session_days(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.SessionDaysRead:
    """The weekday the athlete prefers for each kind of session, with its ETag. Version 0 until first saved."""
    days = ts_service.read_session_days(token_user_id, db)
    core_etag.set_etag(response, days.version)
    return days


@router.put(
    "/session-days",
    response_model=ts_schema.SessionDaysRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_session_days(
    request: Request,
    response: Response,
    payload: ts_schema.SessionDays,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.SessionDaysRead:
    """Replace the preferred session days. The suggestion puts each kind of session on its day when it can."""
    days = ts_service.set_session_days(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, days.version)
    return days


@router.get(
    "/strength-settings",
    response_model=ts_schema.StrengthSettingsRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_strength_settings(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.StrengthSettingsRead:
    """The equipment the athlete has for strength work and the weekday picked for each session, with its ETag.

    Version 0 until first saved.
    """
    settings = ts_service.read_strength_settings(token_user_id, db)
    core_etag.set_etag(response, settings.version)
    return settings


@router.put(
    "/strength-settings",
    response_model=ts_schema.StrengthSettingsRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_strength_settings(
    request: Request,
    response: Response,
    payload: ts_schema.StrengthSettings,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.StrengthSettingsRead:
    """Replace the strength settings. The sessions use the equipment and go on the picked days when they can.

    Two picked days that are the same or next to each other, Sunday and Monday included, are refused with 422.
    """
    settings = ts_service.set_strength_settings(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, settings.version)
    return settings


@router.get(
    "/goal",
    response_model=ts_schema.GoalRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_goal(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.GoalRead:
    """The race the athlete aims at, with its ETag. Every field null and version 0 until first saved."""
    goal = ts_service.read_goal(token_user_id, db)
    core_etag.set_etag(response, goal.version)
    return goal


@router.put(
    "/goal",
    response_model=ts_schema.GoalRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_goal(
    request: Request,
    response: Response,
    payload: ts_schema.Goal,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.GoalRead:
    """Replace the race the athlete aims at, or remove it with every field null.

    A road race has a null climb and runs its official distance, or 3 km to a marathon for `road`; a `road` race
    within 3 % of a standard distance is saved and answered as that race, at its official distance. A trail gives
    its climb, 0 when flat. The day is today or later.
    """
    goal = ts_service.set_goal(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, goal.version)
    return goal


@router.get(
    "/declared-level",
    response_model=ts_schema.DeclaredLevelRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_declared_level(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.DeclaredLevelRead:
    """The race time and the VMA the athlete gave, with its ETag. Every field null and version 0 until first saved."""
    level = ts_service.read_declared_level(token_user_id, db)
    core_etag.set_etag(response, level.version)
    return level


@router.put(
    "/declared-level",
    response_model=ts_schema.DeclaredLevelRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_declared_level(
    request: Request,
    response: Response,
    payload: ts_schema.DeclaredLevel,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.DeclaredLevelRead:
    """Replace the race time and the VMA the athlete gave, or clear them with every field null.

    A race is given whole, distance, time and day, or not at all; a VMA with its day, or not at all. Each day is today
    or up to two years before. Until a race or an all-out effort is measured, they place the level.
    """
    level = ts_service.set_declared_level(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, level.version)
    return level


@router.get(
    "/intent",
    response_model=ts_schema.IntentRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_intent(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.IntentRead:
    """The state of mind the athlete trains in, with its ETag. Normal and version 0 until first saved."""
    intent = ts_service.read_intent(token_user_id, db)
    core_etag.set_etag(response, intent.version)
    return intent


@router.put(
    "/intent",
    response_model=ts_schema.IntentRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_intent(
    request: Request,
    response: Response,
    payload: ts_schema.Intent,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.IntentRead:
    """Replace the state of mind the athlete trains in.

    It changes only how far the load aimed at in a usual week rises when the last two weeks were held: not at all in
    maintain, by up to 5 % in normal, by up to 10 % in performance. Quality sessions and the long run do not follow
    it, and lighter weeks keep their own target.
    """
    intent = ts_service.set_intent(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, intent.version)
    return intent


@router.get(
    "/focus",
    response_model=ts_schema.FocusRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_focus(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.FocusRead:
    """The quality the athlete chose to work on, with its ETag.

    Every field but the version is null when nothing was chosen, after the choice was cleared, and from the day after
    `last_day`. The version stays when a choice ends.
    """
    focus = ts_service.read_focus(token_user_id, db)
    core_etag.set_etag(response, focus.version)
    return focus


@router.put(
    "/focus",
    response_model=ts_schema.FocusRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_focus(
    request: Request,
    response: Response,
    payload: ts_schema.Focus,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.FocusRead:
    """Choose a quality to work on for a number of weeks, or clear the choice with both fields null.

    The weeks count from the Monday of the week the choice is saved, this one included: saving again, even the same
    values, counts them anew from this week.
    """
    focus = ts_service.set_focus(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, focus.version)
    return focus


@router.post(
    "/moves",
    status_code=status.HTTP_201_CREATED,
    response_model=ts_schema.Move,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def create_move(
    request: Request,
    payload: ts_schema.MoveCreate,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.Move:
    """Move a session of this week to a day from today to Sunday, in place of an earlier move of it.

    A run session (`main`, `upkeep`, `long`) has the other days planned around it, and a day that must stay easy
    (signs of fatigue, recovery) keeps it off; the day then says so. A strength session (`strength_a`,
    `strength_b`) moves only to one of the `move_days` that `GET /training_status` lists for it, else 400, and the
    runs do not move. A day next to the other strength session is among them unless that one was moved too; the
    other one then moves off it or is dropped for the week. A strength move is refused while strength training is
    turned off in the strength settings.
    """
    return ts_service.create_move(token_user_id, payload, db)


@router.post(
    "/moves/{move_id}/cancel",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def cancel_move(
    request: Request,
    move_id: core_dependencies.UuidId,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> None:
    """Put a moved session back on the day the plan gives it."""
    ts_service.cancel_move(token_user_id, move_id, db)


@router.get(
    "/settings",
    response_model=ts_schema.SettingsRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:read"])],
)
def read_settings(
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> ts_schema.SettingsRead:
    """What the athlete told the module about themselves, with its ETag. Version 0 until first saved."""
    settings = ts_service.read_settings(token_user_id, db)
    core_etag.set_etag(response, settings.version)
    return settings


@router.put(
    "/settings",
    response_model=ts_schema.SettingsRead,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["health:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_settings(
    request: Request,
    response: Response,
    payload: ts_schema.Settings,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.SettingsRead:
    """Save what the athlete tells the module about themselves: the heart rate up to which talking stays easy."""
    settings = ts_service.set_settings(token_user_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, settings.version)
    return settings


@router.put(
    "/activities/{activity_id}/race",
    response_model=ts_schema.RaceFlagResult,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_race_flag(
    request: Request,
    response: Response,
    activity_id: core_dependencies.UuidId,
    payload: ts_schema.RaceFlag,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.RaceFlagResult:
    """Mark a run as a race or not, or let the engine decide with null, at the version of the run read."""
    saved = ts_service.set_race_flag(token_user_id, activity_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, saved.version)
    return saved


@router.put(
    "/activities/{activity_id}/effort",
    response_model=ts_schema.EffortFlagResult,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
)
@core_rate_limit.limiter.limit(core_rate_limit.WRITE)
def set_effort_flag(
    request: Request,
    response: Response,
    activity_id: core_dependencies.UuidId,
    payload: ts_schema.EffortFlag,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    if_match: core_dependencies.IfMatch,
) -> ts_schema.EffortFlagResult:
    """Keep a run out of the efforts that set the level, or take it back in, at the version of the run read."""
    saved = ts_service.set_effort_flag(token_user_id, activity_id, payload, db, if_match=if_match)
    core_etag.set_etag(response, saved.version)
    return saved


@router.get(
    "/activities",
    response_model=core_pagination.Page[ts_schema.ActivitySummary],
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def search_activities(
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
    page: core_pagination.ListPage,
    date_range: core_date_range.DateRangeQuery,
    name_contains: Annotated[
        str | None,
        Query(min_length=1, max_length=250, description="Keep only runs whose name contains this text"),
    ] = None,
) -> core_pagination.Page[ts_schema.ActivitySummary]:
    """One page of the analysed runs, newest first, to mark races older than the recent list."""
    return ts_service.search_runs(
        token_user_id,
        db,
        page_number=page.page_number,
        num_records=page.num_records,
        name_contains=name_contains,
        start_date=date_range.start_date,
        end_date=date_range.end_date,
    )


@router.get(
    "/activities/{activity_id}",
    response_model=ts_schema.ActivityDetail,
    response_model_exclude_unset=True,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_training_status_activity(
    activity_id: core_dependencies.UuidId,
    response: Response,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Contribution of one activity to each kind of work, with its stretches above critical speed and its ETag."""
    detail = ts_service.activity_detail(token_user_id, activity_id, db)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    core_etag.set_etag(response, detail["version"])
    return detail


@router.get(
    "/activities/{activity_id}/laps",
    response_model=ts_schema.LapLabels,
    dependencies=[Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
)
def read_lap_labels(
    activity_id: core_dependencies.UuidId,
    token_user_id: auth_dependencies.CurrentUserId,
    db: core_dependencies.DbSession,
) -> dict[str, Any]:
    """Laps run fast, for a run without a programmed workout."""
    labels = ts_service.lap_labels(token_user_id, activity_id, db)
    if labels is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity analysis not found")
    return labels
