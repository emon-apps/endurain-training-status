"""The run search behind the predictions page: a page of the analysed runs, filtered by name and days."""

import uuid
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.database as core_database
import core.exceptions as core_exceptions
import modules.auth.dependencies as auth_deps
import modules.training_status.router as ts_router
from tests._helpers.auth import MOCK_USER_ID


def _summary(day: str, name: str, sport: str = "running", activity_id: uuid.UUID | None = None) -> dict[str, Any]:
    return {
        "activity_id": activity_id or uuid.uuid4(),
        "day": day,
        "name": name,
        "sport": sport,
        "sub_sport": "generic",
        "minutes": 40.0,
        "distance": 10000,
        "ascent": 20,
        "load": 80.0,
        "method": "strap",
        "uncertainty": 0.1,
        "hr_source": "strap",
        "hr_score": 1.0,
        "speed_score": 1.0,
        "flags": [],
        "hard": False,
        "race": False,
        "is_race": None,
        "ignored": False,
        "low": 30.0,
        "high": 50.0,
        "fast_seconds": 0.0,
        "fast_metres": 0.0,
    }


@pytest.fixture
def search():
    """Seed analysed runs, by default the caller's, and return the seeder, a getter of the route and `get_status`."""
    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(ts_router.router, prefix="/training_status")
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: MOCK_USER_ID
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[core_database.get_db] = lambda: MagicMock()
    client = TestClient(app)

    def seed(*summaries: dict[str, Any], user_id: uuid.UUID = MOCK_USER_ID) -> None:
        ts_router.ts_service._summaries.setdefault(user_id, {}).update({s["activity_id"]: s for s in summaries})

    def get(**params: Any) -> Any:
        return client.get("/training_status/activities", params=params)

    with (
        patch.object(ts_router.ts_service, "get_status") as get_status,
        patch.dict(ts_router.ts_service._summaries, {MOCK_USER_ID: {}}),
    ):
        yield seed, get, get_status


def test_the_total_counts_the_matching_runs_not_the_page(search):
    seed, get, _ = search
    seed(
        _summary("2025-04-06", "Semi de Paris"),
        _summary("2024-04-07", "Semi de Paris"),
        _summary("2023-04-02", "Semi de Paris"),
        _summary("2025-05-01", "Footing"),
    )

    first = get(name_contains="semi", num_records=2)
    second = get(name_contains="semi", num_records=2, page_number=2)

    assert first.status_code == 200
    body = first.json()
    assert [item["day"] for item in body["items"]] == ["2025-04-06", "2024-04-07"]
    assert (body["total"], body["page"], body["num_records"], body["next"]) == (3, 1, 2, 2)
    assert [item["day"] for item in second.json()["items"]] == ["2023-04-02"]
    assert second.json()["next"] is None


def test_the_name_filter_ignores_case(search):
    seed, get, _ = search
    seed(_summary("2025-04-06", "MARATHON DE PARIS"), _summary("2025-04-01", "Footing"))

    body = get(name_contains="marathon").json()

    assert [item["name"] for item in body["items"]] == ["MARATHON DE PARIS"]
    assert body["total"] == 1


def test_the_day_range_is_inclusive(search):
    seed, get, _ = search
    seed(
        _summary("2025-02-28", "Avant"),
        _summary("2025-03-01", "Premier"),
        _summary("2025-03-31", "Dernier"),
        _summary("2025-04-01", "Après"),
    )

    body = get(start_date="2025-03-01", end_date="2025-03-31").json()

    assert [item["name"] for item in body["items"]] == ["Dernier", "Premier"]
    assert body["total"] == 2


def test_an_activity_that_is_not_a_run_is_left_out(search):
    seed, get, _ = search
    seed(_summary("2025-04-06", "Sortie vélo", sport="cycling"), _summary("2025-04-05", "Sortie course"))

    body = get(name_contains="sortie").json()

    assert [item["name"] for item in body["items"]] == ["Sortie course"]
    assert body["total"] == 1


def test_the_name_and_the_days_must_both_match(search):
    seed, get, _ = search
    seed(
        _summary("2025-04-06", "Semi de Paris"),
        _summary("2024-04-07", "Semi de Paris"),
        _summary("2025-04-10", "Footing"),
    )

    body = get(name_contains="semi", start_date="2025-01-01", end_date="2025-12-31").json()

    assert [(item["name"], item["day"]) for item in body["items"]] == [("Semi de Paris", "2025-04-06")]
    assert body["total"] == 1


def test_without_a_filter_every_run_is_listed_newest_first(search):
    seed, get, _ = search
    seed(
        _summary("2024-01-01", "Ancienne"),
        _summary("2025-04-06", "Matin", activity_id=uuid.UUID("10000000-0000-4000-8000-000000000000")),
        _summary("2025-04-06", "Soir", activity_id=uuid.UUID("20000000-0000-4000-8000-000000000000")),
    )

    body = get().json()

    assert [item["name"] for item in body["items"]] == ["Soir", "Matin", "Ancienne"]
    assert body["total"] == 3


def test_the_status_of_the_caller_is_read_before_the_search(search):
    seed, get, get_status = search
    seed(_summary("2025-04-06", "Semi de Paris"))

    get(name_contains="semi")

    get_status.assert_called_once()
    assert get_status.call_args.args[0] == MOCK_USER_ID


def test_the_search_ignores_the_case_of_what_was_typed(search):
    seed, get, _ = search
    seed(_summary("2025-04-06", "semi de Paris"), _summary("2025-04-01", "Footing"))

    body = get(name_contains="SEMI").json()

    assert [item["name"] for item in body["items"]] == ["semi de Paris"]
    assert body["total"] == 1


def test_the_runs_of_another_user_are_never_listed(search):
    seed, get, _ = search
    other = uuid.UUID("00000000-0000-4000-8000-000000000002")
    seed(_summary("2025-04-06", "Semi de Paris"))
    seed(
        _summary("2025-04-07", "Semi de Paris", activity_id=uuid.UUID("30000000-0000-4000-8000-000000000000")),
        user_id=other,
    )

    body = get(name_contains="semi").json()

    assert [item["day"] for item in body["items"]] == ["2025-04-06"]
    assert body["total"] == 1
