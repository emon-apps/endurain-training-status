"""Routes of the activity track lock: request shape and status codes."""

import uuid
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.exceptions as core_exceptions
from modules.activities.activity_track import schema

_ACTIVITY = "00000000-0000-4000-8000-000000000001"
_TRACK = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
_SERVICE = "modules.activities.activity_track.router.activity_track_service"
_AUTH = {"Authorization": "Bearer x"}


def _client(mock_db) -> TestClient:
    import core.database as core_db
    import modules.activities.activity_track.router as router
    import modules.auth.dependencies as auth_deps

    app = FastAPI()
    core_exceptions.register_exception_handlers(app)
    app.include_router(router.router)
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[auth_deps.get_current_user_id] = lambda: uuid.UUID(int=1)
    app.dependency_overrides[core_db.get_db] = lambda: mock_db
    return TestClient(app)


def _lock() -> schema.TrackLockRead:
    now = datetime(2026, 10, 9, 10, 30, tzinfo=UTC)
    return schema.TrackLockRead(
        id=uuid.uuid4(),
        activity_id=uuid.UUID(_ACTIVITY),
        created_at=now,
        track=schema.TrackRef(id=_TRACK, name="Orsay", lap_m=333.3),
        lane=4,
        started_at=now,
        ended_at=now,
        distance_m=8892.0,
        gps_distance_m=9104.0,
        total_distance_m=11336.0,
        lap_seconds=[110.0],
        laps=[],
        points=[],
    )


class TestCreate:
    @patch(f"{_SERVICE}.create_lock")
    def test_a_known_track_and_a_lane_create_the_lock(self, create, mock_db):
        create.return_value = _lock()
        response = _client(mock_db).post(
            f"/activities/{_ACTIVITY}/track-lock", json={"track_id": str(_TRACK), "lane": 4}, headers=_AUTH
        )
        assert response.status_code == 201
        assert response.json()["distance_m"] == 8892.0
        assert create.call_args.args[2] == schema.TrackLockCreate(track_id=_TRACK, lane=4)

    @patch(f"{_SERVICE}.create_lock")
    def test_a_track_must_be_named_once(self, create, mock_db):
        client = _client(mock_db)
        both = {"track_id": str(_TRACK), "new_track": {"name": "Orsay", "lap_m": 333.3}, "lane": 1}
        for body in (both, {"lane": 1}):
            assert client.post(f"/activities/{_ACTIVITY}/track-lock", json=body, headers=_AUTH).status_code == 422
        create.assert_not_called()

    @patch(f"{_SERVICE}.create_lock")
    def test_a_lane_beyond_the_eighth_is_refused(self, create, mock_db):
        body = {"track_id": str(_TRACK), "lane": 9}
        response = _client(mock_db).post(f"/activities/{_ACTIVITY}/track-lock", json=body, headers=_AUTH)
        assert response.status_code == 422
        create.assert_not_called()

    @patch(f"{_SERVICE}.create_lock")
    def test_an_activity_already_locked_is_a_conflict(self, create, mock_db):
        create.side_effect = core_exceptions.ConflictError("This activity is already locked on a track")
        body = {"new_track": {"name": "Stade", "lap_m": 400}, "lane": 2}
        response = _client(mock_db).post(f"/activities/{_ACTIVITY}/track-lock", json=body, headers=_AUTH)
        assert response.status_code == 409


class TestPreview:
    @patch(f"{_SERVICE}.preview_lock")
    def test_a_trace_without_a_lap_on_the_track_is_refused(self, preview, mock_db):
        preview.side_effect = core_exceptions.InvalidInputError("This activity has no lap run on that track")
        body = {"track_id": str(_TRACK), "lane": 1}
        response = _client(mock_db).post(f"/activities/{_ACTIVITY}/track-lock/preview", json=body, headers=_AUTH)
        assert response.status_code == 400


class TestReadAndDelete:
    @patch(f"{_SERVICE}.read_lock", return_value=None)
    def test_an_activity_not_locked_reads_null(self, _read, mock_db):
        response = _client(mock_db).get(f"/activities/{_ACTIVITY}/track-lock", headers=_AUTH)
        assert response.status_code == 200
        assert response.json() is None

    @patch(f"{_SERVICE}.read_lock")
    def test_another_users_activity_is_not_found(self, read, mock_db):
        read.side_effect = core_exceptions.NotFoundError("Activity not found")
        response = _client(mock_db).get(f"/activities/{_ACTIVITY}/track-lock", headers=_AUTH)
        assert response.status_code == 404

    @patch(f"{_SERVICE}.delete_lock", return_value=None)
    def test_removing_the_lock_answers_no_content(self, delete, mock_db):
        response = _client(mock_db).delete(f"/activities/{_ACTIVITY}/track-lock", headers=_AUTH)
        assert response.status_code == 204
        assert delete.call_args.args[:2] == (uuid.UUID(_ACTIVITY), uuid.UUID(int=1))


class TestListTracks:
    @patch(f"{_SERVICE}.list_tracks")
    def test_tracks_near_an_activity_are_asked_for_by_query(self, list_tracks, mock_db):
        list_tracks.return_value = schema.TrackPage.build([], 0, 1, 25)
        response = _client(mock_db).get(f"/activity-tracks?near_activity_id={_ACTIVITY}", headers=_AUTH)
        assert response.status_code == 200
        assert list_tracks.call_args.args[1] == uuid.UUID(_ACTIVITY)


class TestEligibility:
    @patch(f"{_SERVICE}.track_lock_eligibility")
    def test_whether_the_activity_can_be_locked_is_read(self, eligibility, mock_db):
        eligibility.return_value = schema.TrackLockEligibility(eligible=False)
        response = _client(mock_db).get(f"/activities/{_ACTIVITY}/track-lock/eligibility", headers=_AUTH)
        assert response.status_code == 200
        assert response.json() == {"eligible": False}
        assert eligibility.call_args.args[:2] == (uuid.UUID(_ACTIVITY), uuid.UUID(int=1))

    @patch(f"{_SERVICE}.track_lock_eligibility")
    def test_another_users_activity_is_not_found(self, eligibility, mock_db):
        eligibility.side_effect = core_exceptions.NotFoundError("Activity not found")
        response = _client(mock_db).get(f"/activities/{_ACTIVITY}/track-lock/eligibility", headers=_AUTH)
        assert response.status_code == 404
