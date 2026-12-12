"""Downloading the sessions left to run this week as an iCalendar file, for the signed-in athlete alone."""

import uuid
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import jasil.testing as jasil_testing
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.router as ts_router
from modules.training_status import service as ts_service
from tests._helpers.auth import MOCK_USER_ID, OTHER_USER_ID

ACTION = "training_status.week_calendar.download"
MONDAY = date(2026, 11, 23)


def _week(minutes: int, *, kind: str = "easy") -> dict[str, Any]:
    days = [
        {
            "day": (MONDAY + timedelta(days=i)).isoformat(),
            "is_done": False,
            "kind": kind,
            "minutes": minutes,
            "optional": False,
            "session": None,
            "distance_km": None,
            "km": None,
            "reasons": [],
        }
        for i in range(7)
    ]
    paces = {"easy": 380.0, "endurance_slow": 372.0, "endurance_fast": 350.0}
    return {"day": MONDAY.isoformat(), "days": days, "paces": paces, "strength": {"sessions": []}}


@pytest.fixture
def athletes() -> dict[uuid.UUID, dict[str, Any]]:
    """The status of each user: this one runs 41 minutes a day, the other 77."""
    return {MOCK_USER_ID: {"suggestion": _week(41)}, OTHER_USER_ID: {"suggestion": _week(77)}}


@pytest.fixture
def language() -> str:
    """The language of the signed-in athlete's account."""
    return "en"


@pytest.fixture
def calendar(athletes, language):
    """A client of the training status routes signed in as ``MOCK_USER_ID``, the users whose status was read and
    the database session."""
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    db = MagicMock()
    app.dependency_overrides[core_database.get_db] = lambda: db
    readers: list[uuid.UUID] = []

    def status(user_id: uuid.UUID, _db: Any) -> dict[str, Any]:
        readers.append(user_id)
        return athletes[user_id]

    with (
        patch.object(ts_service, "get_status", status),
        patch.object(
            ts_service.users_integration,
            "require_user",
            lambda user_id, _db: SimpleNamespace(preferred_language=language),
        ),
    ):
        yield TestClient(app), readers, db


def test_the_week_downloads_as_a_calendar_file_that_no_cache_keeps(calendar):
    client, _, db = calendar

    with jasil_testing.capture_audit() as audit:
        response = client.get("/training_status/week/calendar")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert response.headers["content-disposition"] == 'attachment; filename="week.ics"'
    assert response.headers["cache-control"] == "no-store"
    assert response.text.startswith("BEGIN:VCALENDAR\r\n")
    assert response.text.count("BEGIN:VEVENT") == 7
    entry = audit.assert_audited(
        ACTION, target_type="user", target_id=str(MOCK_USER_ID), target_owner_id=str(MOCK_USER_ID)
    )
    assert not entry.details
    assert len(audit.matching(ACTION)) == 1
    db.commit.assert_called_once()


@pytest.mark.parametrize("language", ["fr"])
def test_the_calendar_is_named_after_the_training_status_in_the_account_s_language(calendar):
    client, _, _ = calendar

    text = client.get("/training_status/week/calendar").text

    assert "X-WR-CALNAME:Statut d'entraînement\r\n" in text
    assert "SUMMARY:Footing facile\r\n" in text


def test_the_file_and_its_name_carry_nothing_of_the_athlete(calendar):
    client, _, _ = calendar

    response = client.get("/training_status/week/calendar")

    assert str(MOCK_USER_ID) not in response.text
    assert MOCK_USER_ID.hex not in response.text
    assert str(MOCK_USER_ID) not in response.headers["content-disposition"]


def test_the_athlete_reads_their_own_week_and_never_another_s(calendar):
    client, readers, _ = calendar

    text = client.get("/training_status/week/calendar").text

    assert readers == [MOCK_USER_ID]
    assert "DESCRIPTION:41 min" in text
    assert "77 min" not in text


@pytest.mark.parametrize(
    "status",
    [
        {"suggestion": None},
        {"suggestion": _week(0, kind="pause")},
        {"suggestion": _week(30) | {"days": [_week(30)["days"][0] | {"optional": True}]}},
        {"suggestion": _week(30) | {"days": [_week(30)["days"][0] | {"is_done": True}]}},
    ],
    ids=["no plan", "paused", "optional only", "all run"],
)
def test_a_week_with_nothing_left_to_run_is_not_found_and_records_nothing(calendar, athletes, status):
    client, _, db = calendar
    athletes[MOCK_USER_ID] = status

    with jasil_testing.capture_audit() as audit:
        response = client.get("/training_status/week/calendar")

    assert response.status_code == 404
    audit.assert_not_audited(ACTION)
    db.commit.assert_not_called()


def test_a_request_without_a_session_is_refused(athletes):
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()

    with patch.object(ts_service, "get_status") as status, jasil_testing.capture_audit() as audit:
        response = TestClient(app).get("/training_status/week/calendar")

    assert response.status_code == 401
    status.assert_not_called()
    audit.assert_not_audited(ACTION)
