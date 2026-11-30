"""Tests for websocket.dependencies module."""

import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import WebSocketException
from fastapi.middleware.cors import CORSMiddleware
from jasil.backends.state_memory import MemoryState
from jasil.testing import FixedClock

import core.config as core_config
import core.logger as core_logger
import modules.websocket.dependencies as websocket_dependencies

USER = uuid.UUID("2f6d8b52-47a0-4c3e-9a51-0c1e5d7b8a90")
SESSION_1 = uuid.UUID("5b0f6c1e-2d3a-4b7c-8e91-3a4d5c6b7e01")


def test_the_ticket_store_runs_over_the_given_state():
    state = MemoryState()

    ticket = websocket_dependencies.get_ws_ticket_store(state, FixedClock()).create_ticket(USER, SESSION_1)

    assert websocket_dependencies.get_ws_ticket_store(state, FixedClock()).consume_ticket(ticket).user_id == USER


def _websocket(origin, allowed):
    headers = {} if origin is None else {"origin": origin}
    return SimpleNamespace(headers=headers, app=SimpleNamespace(state=SimpleNamespace(cors_allow_origins=allowed)))


@pytest.mark.parametrize("origin", [None, "https://endurain.example"])
def test_an_allowed_or_absent_origin_passes(origin):
    websocket_dependencies.require_allowed_origin(_websocket(origin, ["https://endurain.example"]))


def test_a_foreign_origin_is_refused():
    with pytest.raises(WebSocketException) as err:
        websocket_dependencies.require_allowed_origin(_websocket("https://evil.example", ["https://endurain.example"]))

    assert err.value.code == 1008


def test_the_embedded_app_origin_passes_beside_the_host_origin():
    websocket_dependencies.require_allowed_origin(_websocket("https://localhost", ["https://endurain.example"]))


@pytest.mark.parametrize(
    "origin",
    ["http://localhost", "https://localhost:8443", "https://localhost.evil.example", "https://evil.example", "null"],
)
def test_an_origin_near_the_embedded_app_one_is_refused(origin):
    with pytest.raises(WebSocketException) as err:
        websocket_dependencies.require_allowed_origin(_websocket(origin, ["https://endurain.example"]))

    assert err.value.code == 1008


def test_every_other_browser_origin_is_refused_when_none_are_configured():
    websocket = _websocket("https://endurain.example", [])
    del websocket.app.state.cors_allow_origins

    with pytest.raises(WebSocketException):
        websocket_dependencies.require_allowed_origin(websocket)


def test_the_embedded_app_origin_passes_when_none_are_configured():
    websocket = _websocket("https://localhost", [])
    del websocket.app.state.cors_allow_origins

    websocket_dependencies.require_allowed_origin(websocket)


@pytest.mark.parametrize("environment", ["production", "development"])
def test_the_embedded_app_origin_stays_out_of_the_cors_list(environment):
    with (
        patch.object(core_config.settings, "ENVIRONMENT", environment),
        patch.object(core_config, "check_deprecated_env_vars"),
        patch.object(core_config, "check_required_env_vars"),
        patch.object(core_config, "warn_unsafe_settings"),
        patch.object(core_config, "check_required_dirs"),
        patch.object(core_logger, "setup_main_logger"),
    ):
        import main as main_module

        app = main_module.create_app()

    cors_entries = [middleware for middleware in app.user_middleware if middleware.cls is CORSMiddleware]
    assert len(cors_entries) == 1
    assert app.state.cors_allow_origins
    assert websocket_dependencies.EMBEDDED_APP_ORIGIN not in app.state.cors_allow_origins
    assert websocket_dependencies.EMBEDDED_APP_ORIGIN not in cors_entries[0].kwargs["allow_origins"]
