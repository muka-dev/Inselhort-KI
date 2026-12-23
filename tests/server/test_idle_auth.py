"""Auto-Sperre: Nur angemeldete Anfragen zählen als Nutzung (N1)."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi", reason="openjarvis[server] not installed")

from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from openjarvis.core.config import LoginConfig
from openjarvis.core.paths import get_config_dir
from openjarvis.security import accounts, totp
from openjarvis.server.app import create_app

PW = "korrektes pferd 42 ü"
KEY = "oj_sk_testkey"
BEARER = {"Authorization": f"Bearer {KEY}"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    accounts.set_password("anna", PW)
    state = get_config_dir() / "totp-anna.json"
    now = time.time()
    secret, _ = totp.begin_setup(state, "anna")
    totp.confirm_setup(state, totp.totp_now(secret, now - 600), now=now - 600)
    return secret


def _app(*, login: bool, api_key: str = ""):
    sec = SimpleNamespace(
        login=LoginConfig(enabled=login, session_hours=2, idle_minutes=5),
        idle_lock_minutes=1,
    )
    app = create_app(
        MagicMock(), "m", config=SimpleNamespace(security=sec), api_key=api_key
    )
    return app, TestClient(app), app.state.idle_lock


def _expire(idle):
    idle._last = time.monotonic() - 1000
    assert idle.expired()


def _login(client, secret, password=PW, code=None):
    code = code or totp.totp_now(secret, time.time())
    return client.post(
        "/auth/login", json={"username": "anna", "password": password, "code": code}
    )


@pytest.mark.parametrize("path", ["/", "/dashboard", "/health", "/v1/models"])
def test_unauthenticated_get_does_not_count(home, path):
    _, client, idle = _app(login=True)
    _expire(idle)
    client.get(path)
    assert idle.expired(), path


def test_post_to_open_path_does_not_count(home):
    _, client, idle = _app(login=True)
    _expire(idle)
    client.post("/health")
    assert idle.expired()


def test_failed_login_does_not_count(home):
    _, client, idle = _app(login=True)
    _expire(idle)
    assert _login(client, home, password="falsch").status_code == 401
    assert idle.expired()


def test_successful_login_counts(home):
    _, client, idle = _app(login=True)
    _expire(idle)
    assert _login(client, home).status_code == 200
    assert not idle.expired()


def test_authenticated_request_counts_with_session_cookie(home):
    _, client, idle = _app(login=True)
    _login(client, home)
    _expire(idle)
    client.get("/v1/nichts-da")
    assert not idle.expired()


def test_authenticated_request_counts_with_api_key(home):
    _, client, idle = _app(login=False, api_key=KEY)
    _expire(idle)
    client.get("/v1/nichts-da", headers=BEARER)
    assert not idle.expired()


def test_wrong_api_key_does_not_count(home):
    _, client, idle = _app(login=False, api_key=KEY)
    _expire(idle)
    r = client.get("/v1/nichts-da", headers={"Authorization": "Bearer falsch"})
    assert r.status_code == 401
    assert idle.expired()


def test_background_authenticated_request_does_not_count(home):
    _, client, idle = _app(login=True)
    _login(client, home)
    _expire(idle)
    client.get("/v1/nichts-da", headers={"X-OpenJarvis-Background": "1"})
    assert idle.expired()


def test_rejected_websocket_does_not_count(home):
    _, client, idle = _app(login=True, api_key=KEY)
    _expire(idle)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/v1/chat/stream"):
            pass
    assert idle.expired()


def test_accepted_websocket_counts(home):
    _, client, idle = _app(login=False, api_key=KEY)
    _expire(idle)
    with client.websocket_connect("/v1/chat/stream", headers=BEARER):
        assert idle.inflight == 1
    assert not idle.expired()


def test_without_any_auth_every_request_counts(home):
    # Loopback-Standard ohne Anmeldung und Schlüssel: kein "angemeldet" möglich.
    _, client, idle = _app(login=False)
    _expire(idle)
    client.get("/x")
    assert not idle.expired()
