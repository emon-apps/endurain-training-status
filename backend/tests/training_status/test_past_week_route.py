"""A past week of the training status: what was recorded each day beside what was suggested that day."""

import copy
import functools
import uuid
from datetime import date, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.router as ts_router
import modules.training_status.schema as ts_schema
from modules.training_status import service as ts_service
from modules.training_status import status
from tests._helpers.auth import MOCK_USER_ID

from . import histories
from .helpers import activity

FIRST = date(2026, 3, 4)  # a Wednesday: its week starts on 2026-03-02
SUNDAY = date(2026, 5, 31)
TODAY = date(2026, 6, 1)  # the Monday after the week shown
WEEK = date(2026, 5, 25)
FIGURES = ("target", "target_why", "block", "block_week", "mode", "long_km")


def _activities() -> list[status.Activity]:
    """A run every other day, with in the week shown a strength session, a ride and a second run in one day."""
    return [
        *histories.training(FIRST, SUNDAY),
        activity(date(2026, 5, 26), 9001, minutes=45.0, sport="strength"),
        activity(date(2026, 5, 28), 9002, minutes=60.0, sport="cycling", sub_sport="road", distance=24000.0),
        activity(date(2026, 5, 27), 9003, minutes=20.0, distance=20 * 60 * 3.2),
    ]


@functools.cache
def _built(
    day: date,
) -> tuple[dict[str, Any], dict[uuid.UUID, dict[str, Any]], dict[str, Any], list[status.Activity]]:
    """The status of a day, from what was recorded before or on it, with the activities it was built from."""
    activities = [a for a in _activities() if a.day <= day]
    body, summaries, context = ts_service.compute_status(
        activities, histories.health(day), 190.0, "profile", "male", day
    )
    return body, summaries, context, activities


@functools.cache
def _row(day: date) -> dict[str, Any]:
    """The suggestion of a day as the nightly pass keeps it: built from the days before, as the route sends it."""
    body, _, _ = ts_service.compute_status(
        [a for a in _activities() if a.day < day], histories.health(day), 190.0, "profile", "male", day
    )
    return ts_schema.Suggestion.model_validate(body["suggestion"]).model_dump(
        mode="json", by_alias=True, exclude_unset=True
    )


def _days(start: date = WEEK) -> list[date]:
    return [start + timedelta(days=i) for i in range(7)]


class _Clock(date):
    @classmethod
    def today(cls) -> date:
        return TODAY


@pytest.fixture
def pauses() -> dict[uuid.UUID, list[ts_schema.Pause]]:
    """The declared pauses by user, none to begin with."""
    return {}


@pytest.fixture
def week(pauses):
    """Publish the status built on the Sunday of the week shown; return a getter of the route, the kept rows by
    user and the users whose rows or pauses were read."""
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    client = TestClient(app)
    rows: dict[uuid.UUID, dict[date, dict[str, Any]]] = {MOCK_USER_ID: {}}
    readers: list[uuid.UUID] = []

    def kept(user_id: uuid.UUID, first: date, last: date, db: Any) -> dict[date, dict[str, Any]]:
        readers.append(user_id)
        return {day: row for day, row in rows.get(user_id, {}).items() if first <= day <= last}

    def declared(user_id: uuid.UUID, db: Any) -> list[ts_schema.Pause]:
        readers.append(user_id)
        return pauses.get(user_id, [])

    def get(start: date | str) -> Any:
        return client.get(f"/training_status/weeks/{start}")

    _, summaries, context, activities = _built(SUNDAY)
    with (
        patch.object(ts_service, "get_status"),
        patch.object(ts_service, "date", _Clock),
        patch.object(ts_service.ts_crud, "get_suggestions", kept),
        patch.object(ts_service.ts_crud, "get_pauses", declared),
        patch.dict(ts_service._summaries),
        patch.dict(ts_service._context),
    ):
        ts_service.publish(MOCK_USER_ID, summaries, context, activities)
        yield get, rows, readers


def test_a_week_recorded_every_day_gives_each_day_its_suggestion_and_the_last_figures(week):
    get, rows, _ = week
    rows[MOCK_USER_ID].update({day: _row(day) for day in _days()})

    response = get(WEEK)

    assert response.status_code == 200
    assert "etag" not in response.headers
    body = response.json()
    assert body["start_date"] == WEEK.isoformat()
    assert [d["date"] for d in body["days"]] == [day.isoformat() for day in _days()]
    assert [d["planned"] for d in body["days"]] == [_row(day)["days"][0] for day in _days()]
    assert body["week"] == {k: _row(SUNDAY)["week"].get(k) for k in FIGURES}


def test_a_week_without_any_row_gives_what_was_done_alone(week):
    get, _, _ = week

    body = get(WEEK).json()

    assert body["week"] is None
    assert [d["planned"] for d in body["days"]] == [None] * 7
    assert body["days"][5]["done"] == {
        "day": "2026-05-30",
        "load": 0,
        "minutes": 0,
        "km": 0.0,
        "hard": False,
        "activity_id": None,
    }
    assert body["days"][0]["done"]["minutes"] > 0


def test_a_week_recorded_half_way_leaves_the_later_days_without_a_suggestion(week):
    get, rows, _ = week
    recorded = _days()[:3]
    rows[MOCK_USER_ID].update({day: _row(day) for day in recorded})

    body = get(WEEK).json()

    assert [d["planned"] for d in body["days"]] == [_row(day)["days"][0] for day in recorded] + [None] * 4
    assert body["week"] == {k: _row(recorded[-1])["week"].get(k) for k in FIGURES}


def test_the_sunday_run_is_counted_in_its_week(week):
    get, _, _ = week

    sunday = get(WEEK).json()["days"][6]

    assert sunday["date"] == SUNDAY.isoformat()
    assert (sunday["done"]["day"], sunday["done"]["minutes"], sunday["done"]["km"]) == ("2026-05-31", 50, 9.6)
    assert sunday["done"]["load"] > 0


def test_the_figures_are_those_of_the_last_row_kept_that_week(week):
    get, rows, _ = week
    monday, wednesday = copy.deepcopy(_row(WEEK)), copy.deepcopy(_row(WEEK + timedelta(days=2)))
    wednesday["week"].update(target=1.0, mode="light")
    rows[MOCK_USER_ID].update({WEEK: monday, WEEK + timedelta(days=2): wednesday})

    figures = get(WEEK).json()["week"]

    assert (figures["target"], figures["mode"]) == (1.0, "light")
    assert monday["week"]["target"] != 1.0


@pytest.mark.parametrize("code", ["light_full_weeks", "light_block"])
def test_a_week_kept_as_a_light_one_is_read_with_its_reason(week, code):
    get, rows, _ = week
    row = copy.deepcopy(_row(WEEK))
    row["week"].update(target_why={"code": code}, mode="light")
    rows[MOCK_USER_ID][WEEK] = row

    response = get(WEEK)

    assert response.status_code == 200
    assert response.json()["week"]["target_why"]["code"] == code


def test_a_figure_missing_from_the_kept_row_is_absent_from_the_week(week):
    get, rows, _ = week
    row = copy.deepcopy(_row(WEEK))
    assert {"long_km", "target_why"} <= row["week"].keys()
    del row["week"]["long_km"], row["week"]["target_why"]
    rows[MOCK_USER_ID][WEEK] = row

    figures = get(WEEK).json()["week"]

    assert figures.keys() == {k for k in FIGURES if k in row["week"]}
    assert "long_km" not in figures and "target_why" not in figures


def _paused(day: date) -> dict[str, Any]:
    """The row kept on a day of a pause: every day paused, and of the week only its start and what was done."""
    row = copy.deepcopy(_row(day))
    for suggested in row["days"]:
        suggested.update(kind="pause", session=None)
    row["week"] = {"start": WEEK.isoformat(), "done_days": row["week"]["done_days"]}
    return row


def test_a_week_ended_in_a_pause_keeps_the_figures_suggested_before_it(week):
    get, rows, _ = week
    before = _days()[:3]
    rows[MOCK_USER_ID].update({day: _row(day) for day in before})
    rows[MOCK_USER_ID].update({day: _paused(day) for day in _days()[3:]})

    body = get(WEEK).json()

    assert body["week"] == {k: _row(before[-1])["week"].get(k) for k in FIGURES}
    assert body["days"][6]["planned"]["kind"] == "pause"


def test_a_week_paused_throughout_has_no_figures(week):
    get, rows, _ = week
    rows[MOCK_USER_ID].update({day: _paused(day) for day in _days()})

    body = get(WEEK).json()

    assert body["week"] is None
    assert [d["planned"]["kind"] for d in body["days"]] == ["pause"] * 7


def test_what_was_done_each_day_is_what_the_week_showed_before_today(week):
    get, _, _ = week
    body, _, _, _ = _built(SUNDAY)
    shown = body["suggestion"]["week"]["done_days"]
    assert [d["day"] for d in shown] == [day.isoformat() for day in _days()[:6]]

    days = get(WEEK).json()["days"]

    assert [d["done"] for d in days[:6]] == shown


def test_each_day_opens_on_its_heaviest_run_alike_in_the_past_week_and_in_the_week_in_progress(week):
    get, _, _ = week
    shown = _built(SUNDAY)[0]["suggestion"]["week"]["done_days"]
    # Tuesday strength alone, Wednesday a run and a shorter one, Thursday a ride alone, Saturday nothing.
    opened = [42, None, 43, None, 44, None, 45]

    days = get(WEEK).json()["days"]

    assert [d["done"]["activity_id"] for d in days] == opened
    assert [d["activity_id"] for d in shown] == opened[:6]
    assert _built(date(2026, 5, 27))[0]["suggestion"]["done_today"]["activity_id"] == 43


def test_a_row_kept_before_the_days_named_their_run_is_still_read(week):
    get, rows, _ = week
    row = copy.deepcopy(_row(WEEK + timedelta(days=3)))
    assert [d["activity_id"] for d in row["week"]["done_days"]] == [42, None, 43]
    for done in row["week"]["done_days"]:
        del done["activity_id"]
    rows[MOCK_USER_ID][WEEK + timedelta(days=3)] = row

    response = get(WEEK)

    assert response.status_code == 200
    assert response.json()["days"][2]["done"]["activity_id"] == 43
    today = ts_schema.SuggestionDone.model_validate({"load": 0, "minutes": 0, "km": 0.0, "hard": False})
    assert today.activity_id is None


def test_a_day_other_than_a_monday_is_refused(week):
    get, _, _ = week

    assert get(WEEK + timedelta(days=1)).status_code == 422
    assert get(SUNDAY).status_code == 422
    assert get(WEEK).status_code == 200


def test_this_week_is_not_a_past_week(week):
    get, _, _ = week

    assert get(TODAY).status_code == 404
    assert get(TODAY - timedelta(days=7)).status_code == 200


class _Wednesday(date):
    @classmethod
    def today(cls) -> date:
        return TODAY + timedelta(days=2)


def test_this_week_is_not_a_past_week_from_its_middle(week):
    get, _, _ = week

    with patch.object(ts_service, "date", _Wednesday):
        assert get(TODAY).status_code == 404
        assert get(TODAY - timedelta(days=7)).status_code == 200


def test_next_week_is_not_a_past_week(week):
    get, _, _ = week

    assert get(TODAY + timedelta(days=7)).status_code == 404
    assert get(WEEK).status_code == 200


def test_a_week_before_the_first_activity_is_not_found(week):
    get, _, _ = week

    assert get(date(2026, 2, 23)).status_code == 404
    assert get(date(2026, 3, 2)).status_code == 200


def test_the_week_of_the_first_activity_has_no_week_before_it(week):
    get, _, _ = week

    first = get(date(2026, 3, 2)).json()
    second = get(date(2026, 3, 9)).json()

    assert first["previous_start_date"] is None
    assert second["previous_start_date"] == "2026-03-02"
    assert get(WEEK).json()["previous_start_date"] == "2026-05-18"


def test_the_weeks_of_another_user_are_not_read(week):
    get, rows, readers = week
    other = uuid.UUID("00000000-0000-4000-8000-000000000002")
    rows[other] = {day: _row(day) for day in _days()}
    rows[other][WEEK] = _monday(USUAL)

    body = get(WEEK).json()

    assert set(readers) == {MOCK_USER_ID}
    assert body["review"] is None
    assert body["week"] is None
    assert [d["planned"] for d in body["days"]] == [None] * 7


def test_the_activities_of_another_user_are_not_read(week):
    get, _, _ = week
    other = uuid.UUID("00000000-0000-4000-8000-000000000002")
    assert get(WEEK).status_code == 200

    context, summaries = ts_service._context.pop(MOCK_USER_ID), ts_service._summaries.pop(MOCK_USER_ID)
    with (
        patch.dict(ts_service._context, {other: context}),
        patch.dict(ts_service._summaries, {other: summaries}),
    ):
        assert get(WEEK).status_code == 404


@pytest.mark.parametrize(
    ("spoil", "fault"),
    [
        (lambda row: row["days"][0].update(kind="sprint"), ValidationError),
        (lambda row: row["week"].update(target_why={"code": "whim"}), ValidationError),
        (lambda row: row.update(week={}), ValidationError),
        (lambda row: row.pop("days"), KeyError),
        (lambda row: row.update(days=[]), IndexError),
        (lambda row: row["days"][3].update(kind="sprint"), ValidationError),
    ],
    ids=["kind of day", "reason of the week", "empty week", "no days", "empty days", "kind of a later day"],
)
def test_an_unreadable_kept_row_is_a_fault(week, spoil, fault):
    _, rows, _ = week
    row = copy.deepcopy(_row(WEEK))
    spoil(row)
    rows[MOCK_USER_ID][WEEK] = row

    with pytest.raises(fault):
        ts_service.read_past_week(MOCK_USER_ID, WEEK, MagicMock())


# kind and distance_km of each day of the week, as a Monday row lists them
USUAL = [
    ("easy", None),
    ("quality", None),
    ("easy", None),
    ("rest", None),
    ("quality", None),
    ("easy", None),
    ("long", 20.0),
]
PROJECTED_KM = 45.0


def _monday(days: list[tuple[str, float | None]], projected_km: float = PROJECTED_KM) -> dict[str, Any]:
    """The row kept on the Monday of the week shown, with the days and the kilometres it suggested."""
    row = copy.deepcopy(_row(WEEK))
    for suggested, (kind, distance_km) in zip(row["days"], days, strict=True):
        suggested.update(kind=kind, distance_km=distance_km)
    row["week"]["projected_km"] = projected_km
    return row


def _tempo_km() -> float:
    return histories.tempo(date(2026, 5, 29), 0).distance / 1000


def test_a_week_whose_monday_was_kept_is_weighed_against_it(week):
    get, rows, _ = week
    rows[MOCK_USER_ID][WEEK] = _monday(USUAL)

    body = get(WEEK).json()

    # Runs on Monday, Wednesday (twice), Friday (the tempo) and Sunday; the ride on Thursday is not running.
    tempo = _tempo_km()
    assert tempo > 9.6
    assert body.get("review") is not None, body["days"]
    review = body["review"]
    assert review["km"] == {"planned": PROJECTED_KM, "done": pytest.approx(9.6 + 9.6 + 3.84 + tempo + 9.6)}
    assert review["sessions"] == {"planned": 2, "done": 1}
    assert review["longest_km"] == {"planned": 20.0, "done": pytest.approx(tempo)}


def test_a_week_whose_monday_kept_no_long_run_has_no_longest_run(week):
    get, rows, _ = week
    rows[MOCK_USER_ID][WEEK] = _monday([(k, None) if k != "long" else ("easy", None) for k, _ in USUAL])

    review = get(WEEK).json()["review"]

    assert review["longest_km"] is None
    assert review["sessions"]["planned"] == 2


def test_a_week_without_its_monday_row_has_no_review(week):
    get, rows, _ = week
    later = _days()[1:]
    rows[MOCK_USER_ID].update({day: _row(day) for day in later})
    assert rows[MOCK_USER_ID][later[0]]["week"].get("projected_km") is not None

    body = get(WEEK).json()

    assert body["review"] is None
    assert [d["planned"] for d in body["days"]] == [None] + [_row(day)["days"][0] for day in later]


def test_a_week_paused_on_its_monday_has_no_review(week):
    get, rows, _ = week
    rows[MOCK_USER_ID].update({day: _paused(day) for day in _days()})

    assert get(WEEK).json()["review"] is None


def test_a_session_offered_again_on_the_days_after_it_was_skipped_counts_once(week):
    get, rows, _ = week
    # Planned on Tuesday, skipped, offered again on Wednesday and Thursday, run on Friday.
    offered = ["easy", "quality", "quality", "quality", "quality", "easy", "long"]
    rows[MOCK_USER_ID].update({day: copy.deepcopy(_row(day)) for day in _days()[1:]})
    for day, kind in zip(_days()[1:], offered[1:], strict=True):
        rows[MOCK_USER_ID][day]["days"][0]["kind"] = kind
    rows[MOCK_USER_ID][WEEK] = _monday(USUAL)

    review = get(WEEK).json()["review"]

    assert review["sessions"]["planned"] == 2


def test_a_week_mostly_paused_after_a_usual_monday_has_no_review(week, pauses):
    get, rows, _ = week
    rows[MOCK_USER_ID][WEEK] = _monday(USUAL)
    pauses[MOCK_USER_ID] = [
        ts_schema.Pause(id=uuid.uuid4(), first_day=WEEK + timedelta(days=2), last_day=SUNDAY),
    ]

    assert get(WEEK).json()["review"] is None
