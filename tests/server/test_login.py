"""Login mit Passwort und TOTP für Oberfläche und API (Ebene 3)."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi", reason="openjarvis[server] not installed")

from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

from openjarvis.core.paths import get_config_dir
from openjarvis.security import accounts, totp
from openjarvis.server.auth_middleware import (
    CSRF_HEADER,
    AuthMiddleware,
    authenticate_websocket,
)
from openjarvis.server.login_routes import install_login

PW = "korrektes pferd 42 ü"
FAIL = "Anmeldung fehlgeschlagen."
T0 = 1_800_000_000.0
KEY = "oj_sk_testkey"


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    accounts.set_password("anna", PW)
    state = get_config_dir() / "totp-anna.json"
    secret, _ = totp.begin_setup(state, "anna")
    # Einrichtung weit in der Vergangenheit, damit spätere Codes frisch sind.
    codes = totp.confirm_setup(state, totp.totp_now(secret, T0 - 600), now=T0 - 600)
    return {"secret": secret, "recovery": codes, "state": state}


def make_app(api_key="", clock=None, **kw):
    app = FastAPI()
    app.state.api_key = api_key
    store = install_login(app, clock=clock, **kw)
    app.add_middleware(AuthMiddleware, api_key=api_key, sessions=store)

    @app.get("/v1/models")
    async def models():
        return {"models": []}

    @app.post("/v1/act")
    async def act():
        return {"ok": True}

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics():
        return {"requests": 0}

    @app.get("/docs-test")
    async def other():
        return {}

    @app.websocket("/v1/chat/stream")
    async def ws(websocket: WebSocket):
        ok, sub = authenticate_websocket(websocket, websocket.app.state.api_key)
        if not ok:
            await websocket.close(code=1008)
            return
        await websocket.accept(subprotocol=sub)
        await websocket.send_text("hallo")
        await websocket.close()

    return app, store


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def app_client(box, clock):
    app, store = make_app(clock=clock)
    return TestClient(app), store, box, clock


def login(client, box, clock, *, username="anna", password=PW, code=None):
    if code is None:
        code = totp.totp_now(box["secret"], clock())
    return client.post(
        "/auth/login", json={"username": username, "password": password, "code": code}
    )


def test_login_succeeds_with_password_and_totp(app_client):
    client, _, box, clock = app_client
    r = login(client, box, clock)
    assert r.status_code == 200
    assert r.json()["username"] == "anna"
    cookie = r.headers["set-cookie"].lower()
    assert "oj_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/" in cookie
    assert "secure" not in cookie  # http


def test_cookie_secure_when_https_via_trusted_proxy(box, clock):
    app, _ = make_app(clock=clock, trusted_proxies=["testclient"])
    client = TestClient(app)
    code = totp.totp_now(box["secret"], clock())
    r = client.post(
        "/auth/login",
        json={"username": "anna", "password": PW, "code": code},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert r.status_code == 200
    assert "secure" in r.headers["set-cookie"].lower()


def test_forwarded_proto_ignored_from_untrusted_peer(app_client):
    client, _, box, clock = app_client
    code = totp.totp_now(box["secret"], clock())
    r = client.post(
        "/auth/login",
        json={"username": "anna", "password": PW, "code": code},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert r.status_code == 200
    assert "secure" not in r.headers["set-cookie"].lower()


def test_ip_limit_eight_failures_then_lock(app_client):
    client, _, box, clock = app_client
    statuses = []
    for i in range(9):
        r = client.post(
            "/auth/login",
            json={"username": f"user{i}", "password": "falsch", "code": "000000"},
        )
        statuses.append(r.status_code)
    assert statuses[:8] == [401] * 8
    assert statuses[8] == 429


def test_login_fails_with_wrong_password_same_message_as_unknown_user(app_client):
    client, _, box, clock = app_client
    a = login(client, box, clock, password="falsches passwort 99")
    b = login(client, box, clock, username="niemand")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() == {"detail": FAIL}
    assert "set-cookie" not in a.headers


def test_login_fails_with_wrong_code(app_client):
    client, _, box, clock = app_client
    r = login(client, box, clock, code="000000")
    assert r.status_code == 401
    assert r.json() == {"detail": FAIL}


def test_login_with_recovery_code_consumes_it(app_client):
    client, _, box, clock = app_client
    rec = box["recovery"][0]
    assert login(client, box, clock, code=rec).status_code == 200
    r = login(client, box, clock, code=rec)
    assert r.status_code == 401
    assert r.json() == {"detail": FAIL}


def test_user_without_2fa_cannot_login(app_client):
    client, _, box, clock = app_client
    accounts.set_password("bert", PW)
    r = login(client, box, clock, username="bert", code="123456")
    assert r.status_code == 401 and r.json() == {"detail": FAIL}


def test_protected_route_401_without_session(app_client):
    client, *_ = app_client
    for path in ("/v1/models", "/metrics"):
        assert client.get(path).status_code == 401
    assert client.get("/health").status_code == 200
    assert client.get("/auth/status").status_code == 200


def test_protected_route_ok_with_session_cookie(app_client):
    client, _, box, clock = app_client
    login(client, box, clock)
    assert client.get("/v1/models").status_code == 200
    st = client.get("/auth/status").json()
    assert st["authenticated"] is True and st["username"] == "anna"


def test_api_key_still_works(box, clock):
    app, _ = make_app(api_key=KEY, clock=clock)
    client = TestClient(app)
    assert client.get("/v1/models").status_code == 401
    r = client.get("/v1/models", headers={"Authorization": f"Bearer {KEY}"})
    assert r.status_code == 200
    # Bearer-Clients brauchen für POST kein CSRF-Kopfzeile
    r = client.post("/v1/act", headers={"Authorization": f"Bearer {KEY}"})
    assert r.status_code == 200
    r = client.get("/v1/models", headers={"Authorization": "Bearer falsch"})
    assert r.status_code == 401


def test_wrong_bearer_does_not_block_valid_cookie(box, clock):
    app, _ = make_app(api_key=KEY, clock=clock)
    client = TestClient(app)
    login(client, box, clock)
    assert client.get("/v1/models").status_code == 200


def test_session_expires_after_idle(app_client):
    client, _, box, clock = app_client
    login(client, box, clock)
    clock.t += 29 * 60
    assert client.get("/v1/models").status_code == 200
    clock.t += 31 * 60
    assert client.get("/v1/models").status_code == 401
    assert client.get("/auth/status").json()["authenticated"] is False


def test_session_expires_absolute(box, clock):
    app, _ = make_app(clock=clock, session_hours=1, idle_minutes=30)
    client = TestClient(app)
    login(client, box, clock)
    for _ in range(5):
        clock.t += 15 * 60
        assert client.get("/v1/models").status_code in (200, 401)
    assert client.get("/v1/models").status_code == 401


def test_lockout_after_five_failures(app_client):
    client, _, box, clock = app_client
    for _ in range(5):
        r = login(client, box, clock, password="falsches passwort 99")
        assert r.status_code == 401
    r = login(client, box, clock)  # korrekt, aber gesperrt
    assert r.status_code == 429
    assert "Retry-After" in r.headers
    clock.t += 301
    assert login(client, box, clock).status_code == 200


def test_lockout_applies_to_unknown_user_too(app_client):
    client, _, box, clock = app_client
    for _ in range(5):
        login(client, box, clock, username="niemand")
    assert login(client, box, clock, username="niemand").status_code == 429


def test_lock_check_precedes_password_hashing(app_client, monkeypatch):
    client, _, box, clock = app_client
    for _ in range(5):
        login(client, box, clock, password="falsches passwort 99")
    calls = []
    monkeypatch.setattr(accounts, "check_password", lambda *a: calls.append(a) or True)
    assert login(client, box, clock).status_code == 429
    assert calls == []


def test_logout_revokes_session(app_client):
    client, store, box, clock = app_client
    login(client, box, clock)
    token = client.cookies.get("oj_session")
    assert token
    r = client.post("/auth/logout", headers={CSRF_HEADER: "1"})
    assert r.status_code == 200
    assert not store.valid(token)
    client.cookies.set("oj_session", token)
    assert client.get("/v1/models").status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"username": "", "password": "", "code": ""},
        {"username": "anna", "password": "", "code": ""},
        {"username": "ünï\u202e", "password": "pässwörd-€-日本語", "code": "ä€ö"},
        {"username": "a" * 10000, "password": "x" * 100000, "code": "1" * 5000},
        {"username": None, "password": 5, "code": []},
        {},
    ],
)
def test_empty_and_unicode_credentials_rejected_without_500(app_client, payload):
    client, *_ = app_client
    r = client.post("/auth/login", json=payload)
    assert r.status_code == 401
    assert r.json() == {"detail": FAIL}


def test_lone_surrogate_password_is_401_not_500(app_client):
    client, *_ = app_client
    raw = '{"username": "anna", "password": "' + "\\ud800" * 14 + '", "code": "123456"}'
    r = client.post(
        "/auth/login", content=raw, headers={"content-type": "application/json"}
    )
    assert r.status_code == 401 and r.json() == {"detail": FAIL}


def test_non_json_body_is_400_not_500(app_client):
    client, *_ = app_client
    r = client.post(
        "/auth/login",
        content=b"\xff\xfe",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 400


def test_csrf_state_changing_with_cookie_needs_header(app_client):
    client, _, box, clock = app_client
    login(client, box, clock)
    assert client.post("/v1/act").status_code == 403
    assert client.post("/v1/act", headers={CSRF_HEADER: "1"}).status_code == 200
    assert client.post("/v1/act", headers={CSRF_HEADER: "0"}).status_code == 403
    # GET braucht nichts
    assert client.get("/v1/models").status_code == 200


def test_csrf_foreign_origin_rejected_even_with_header(app_client):
    client, _, box, clock = app_client
    login(client, box, clock)
    r = client.post(
        "/v1/act", headers={CSRF_HEADER: "1", "Origin": "https://evil.example"}
    )
    assert r.status_code == 403
    r = client.post(
        "/v1/act", headers={CSRF_HEADER: "1", "Origin": "http://testserver"}
    )
    assert r.status_code == 200


def test_csrf_ignores_forged_x_forwarded_host(app_client):
    client, _, box, clock = app_client
    login(client, box, clock)
    r = client.post(
        "/v1/act",
        headers={
            CSRF_HEADER: "1",
            "Origin": "https://evil.example",
            "X-Forwarded-Host": "evil.example",
        },
    )
    assert r.status_code == 403


def test_websocket_accepts_session_cookie(app_client):
    client, _, box, clock = app_client
    login(client, box, clock)
    token = client.cookies.get("oj_session")
    with client.websocket_connect(
        "/v1/chat/stream", headers={"cookie": f"oj_session={token}"}
    ) as ws:
        assert ws.receive_text() == "hallo"


def test_websocket_rejects_without_or_with_bad_cookie(app_client):
    client, *_ = app_client
    from starlette.websockets import WebSocketDisconnect

    for headers in ({}, {"cookie": "oj_session=gefaelscht"}):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/v1/chat/stream", headers=headers):
                pass


def test_websocket_cookie_with_foreign_origin_rejected(app_client):
    client, _, box, clock = app_client
    login(client, box, clock)
    token = client.cookies.get("oj_session")
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/v1/chat/stream",
            headers={"cookie": f"oj_session={token}", "origin": "https://evil.example"},
        ):
            pass


def test_websocket_api_key_still_works_with_login_enabled(box, clock):
    app, _ = make_app(api_key=KEY, clock=clock)
    client = TestClient(app)
    with client.websocket_connect(
        "/v1/chat/stream", headers={"Authorization": f"Bearer {KEY}"}
    ) as ws:
        assert ws.receive_text() == "hallo"


def test_create_app_wires_login_from_config(box, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from openjarvis.core.config import LoginConfig
    from openjarvis.server.app import create_app

    sec = SimpleNamespace(
        login=LoginConfig(enabled=True, session_hours=2, idle_minutes=5),
        idle_lock_minutes=0,
    )
    cfg = SimpleNamespace(security=sec)
    try:
        app = create_app(MagicMock(), "m", config=cfg)
    except TypeError:
        pytest.skip("create_app-Signatur")
    client = TestClient(app)
    assert client.get("/v1/models").status_code == 401
    assert client.get("/health").status_code == 200
    assert app.state.login_sessions.idle_seconds == 300
    assert app.state.login_sessions.session_seconds == 7200


def test_login_disabled_by_default():
    from openjarvis.core.config import SecurityConfig

    assert SecurityConfig().login.enabled is False
    assert SecurityConfig().login.session_hours == 8
    assert SecurityConfig().login.idle_minutes == 30


def test_bind_safety_allows_non_loopback_with_login():
    from openjarvis.server.auth_middleware import check_bind_safety

    with pytest.raises(SystemExit):
        check_bind_safety("0.0.0.0", api_key="")
    check_bind_safety("0.0.0.0", api_key="", login_enabled=True)


def test_parallel_burst_cannot_exceed_five_hash_evaluations(box, clock, monkeypatch):
    import asyncio

    import httpx

    app, _ = make_app(clock=clock)
    calls = []
    real = accounts.check_password

    def counting(u, p):
        calls.append(1)
        return real(u, p)

    monkeypatch.setattr(accounts, "check_password", counting)

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            body = {"username": "anna", "password": "falsches passwort 99", "code": "1"}
            rs = await asyncio.gather(
                *[c.post("/auth/login", json=body) for _ in range(20)]
            )
            return [r.status_code for r in rs]

    codes = asyncio.run(run())
    assert len(calls) <= 5
    assert codes.count(401) <= 5
    assert codes.count(429) >= 15


def test_event_loop_stays_responsive_during_slow_hash(box, clock, monkeypatch):
    import asyncio
    import time

    import httpx

    app, _ = make_app(clock=clock)

    def slow(u, p):
        time.sleep(1.0)
        return False

    monkeypatch.setattr(accounts, "check_password", slow)

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            body = {"username": "anna", "password": PW, "code": "000000"}
            task = asyncio.create_task(c.post("/auth/login", json=body))
            await asyncio.sleep(0.1)
            t0 = time.monotonic()
            r = await c.get("/health")
            dt = time.monotonic() - t0
            await task
            return r.status_code, dt

    status, dt = asyncio.run(run())
    assert status == 200
    assert dt < 0.5


def test_login_requires_json_content_type(app_client):
    client, _, box, clock = app_client
    code = totp.totp_now(box["secret"], clock())
    raw = '{"username": "anna", "password": "%s", "code": "%s"}' % (PW, code)
    r = client.post(
        "/auth/login",
        content=raw.encode("utf-8"),
        headers={"content-type": "text/plain"},
    )
    assert r.status_code == 415
    assert "set-cookie" not in r.headers


def test_background_polls_do_not_extend_the_session(app_client):
    client, store, box, clock = app_client
    login(client, box, clock)
    token = client.cookies.get("oj_session")
    last = lambda: store._lookup(token, clock(), False)["last"]  # noqa: E731
    start = last()
    clock.t += 60
    background = {"X-OpenJarvis-Background": "1"}
    assert client.get("/v1/models", headers=background).status_code == 200
    assert client.get("/auth/status").json()["authenticated"] is True
    assert last() == start
    client.get("/v1/models")
    assert last() == start + 60


def test_event_websocket_does_not_extend_the_session(app_client):
    from types import SimpleNamespace

    from openjarvis.server.auth_middleware import _session_cookie_valid

    client, store, box, clock = app_client
    login(client, box, clock)
    token = client.cookies.get("oj_session")
    start = store._lookup(token, clock(), False)["last"]
    clock.t += 60

    def ws(path):
        headers = {"cookie": f"oj_session={token}"}
        headers |= {"origin": "http://testserver", "host": "testserver"}
        return SimpleNamespace(headers=headers, scope={"path": path})

    assert _session_cookie_valid(ws("/v1/agents/events"), store)
    assert store._lookup(token, clock(), False)["last"] == start
    assert _session_cookie_valid(ws("/v1/chat/stream"), store)
    assert store._lookup(token, clock(), False)["last"] == start + 60
