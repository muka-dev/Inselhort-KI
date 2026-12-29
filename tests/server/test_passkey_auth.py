"""Tests for passkey (WebAuthn) login. Hardware is mocked: no real security key is used.

The cryptographic verification itself comes from python-webauthn and is replaced
here by stubs, so these tests cover our own logic: challenges, storage, sessions,
the login gate and the endpoints. Real key behaviour needs the acceptance run.
"""

from __future__ import annotations

import base64
import json
import stat
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi", reason="openjarvis[server] not installed")
pytest.importorskip("webauthn", reason="openjarvis[server] not installed")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.server import passkey_auth
from openjarvis.server.auth_middleware import AuthMiddleware
from openjarvis.server.passkey_auth import PasskeyAuth, PasskeyError, PasskeyStore
from openjarvis.server.passkey_routes import router as passkey_router

ORIGIN = "https://inselhort.local:8443"
API_KEY = "oj_sk_test_key"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _credential(cred_id: bytes, challenge: str) -> dict:
    client_data = json.dumps({"challenge": challenge, "origin": ORIGIN})
    return {
        "id": _b64(cred_id),
        "rawId": _b64(cred_id),
        "type": "public-key",
        "response": {"clientDataJSON": _b64(client_data.encode("utf-8"))},
    }


@pytest.fixture
def auth(tmp_path):
    return PasskeyAuth(PasskeyStore(tmp_path / "passkeys.json"), origin=ORIGIN)


@pytest.fixture
def stub_verify(monkeypatch):
    """Replace the library's signature checks with fixed results."""
    monkeypatch.setattr(
        passkey_auth,
        "verify_registration_response",
        lambda **kw: SimpleNamespace(
            credential_id=b"cred-1", credential_public_key=b"pk", sign_count=0
        ),
    )
    monkeypatch.setattr(
        passkey_auth,
        "verify_authentication_response",
        lambda **kw: SimpleNamespace(new_sign_count=7),
    )


class TestStore:
    def test_add_list_remove(self, tmp_path):
        store = PasskeyStore(tmp_path / "p.json")
        store.add({"id": "a", "public_key": "x", "sign_count": 0, "label": "Stick"})
        assert [c["id"] for c in store.all()] == ["a"]
        assert store.remove("a") is True
        assert store.remove("a") is False
        assert store.all() == []

    def test_file_is_private(self, tmp_path):
        store = PasskeyStore(tmp_path / "p.json")
        store.add({"id": "a", "public_key": "x", "sign_count": 0, "label": "Stick"})
        assert stat.S_IMODE((tmp_path / "p.json").stat().st_mode) == 0o600

    def test_sign_count_updated(self, tmp_path):
        store = PasskeyStore(tmp_path / "p.json")
        store.add({"id": "a", "public_key": "x", "sign_count": 0, "label": "Stick"})
        store.update_sign_count("a", 5)
        assert store.all()[0]["sign_count"] == 5


class TestConfig:
    def test_disabled_without_origin(self, tmp_path):
        auth = PasskeyAuth(PasskeyStore(tmp_path / "p.json"), origin="")
        assert auth.enabled is False
        with pytest.raises(PasskeyError):
            auth.registration_options()

    def test_rp_id_is_origin_host(self, auth):
        assert auth.enabled is True
        assert auth.rp_id == "inselhort.local"

    def test_registration_options_require_user_verification(self, auth):
        options = auth.registration_options()
        assert options["rp"]["id"] == "inselhort.local"
        assert options["authenticatorSelection"]["userVerification"] == "required"


class TestRegistration:
    def test_register_stores_credential(self, auth, stub_verify):
        options = auth.registration_options()
        cred = _credential(b"cred-1", options["challenge"])
        result = auth.register(cred, label="Stick links")
        assert result == {"id": _b64(b"cred-1"), "label": "Stick links"}
        assert auth.has_credentials()

    def test_challenge_is_single_use(self, auth, stub_verify):
        options = auth.registration_options()
        cred = _credential(b"cred-1", options["challenge"])
        auth.register(cred)
        with pytest.raises(PasskeyError):
            auth.register(cred)

    def test_wrong_challenge_refused(self, auth, stub_verify):
        auth.registration_options()
        with pytest.raises(PasskeyError):
            auth.register(_credential(b"cred-1", _b64(b"other")))

    def test_expired_challenge_refused(self, auth, stub_verify, monkeypatch):
        options = auth.registration_options()
        now = passkey_auth.time.time()
        monkeypatch.setattr(passkey_auth.time, "time", lambda: now + 10_000)
        with pytest.raises(PasskeyError):
            auth.register(_credential(b"cred-1", options["challenge"]))

    def test_duplicate_key_refused(self, auth, stub_verify):
        options = auth.registration_options()
        auth.register(_credential(b"cred-1", options["challenge"]))
        options = auth.registration_options()
        with pytest.raises(PasskeyError):
            auth.register(_credential(b"cred-1", options["challenge"]))


class TestLogin:
    def test_login_needs_a_registered_passkey(self, auth):
        with pytest.raises(PasskeyError):
            auth.login_options()

    def test_login_issues_session_and_updates_sign_count(self, auth, stub_verify):
        options = auth.registration_options()
        auth.register(_credential(b"cred-1", options["challenge"]))
        options = auth.login_options()
        token = auth.login(_credential(b"cred-1", options["challenge"]))
        assert auth.valid_session(token) is True
        assert auth.store.all()[0]["sign_count"] == 7

    def test_unknown_key_refused(self, auth, stub_verify):
        options = auth.registration_options()
        auth.register(_credential(b"cred-1", options["challenge"]))
        options = auth.login_options()
        with pytest.raises(PasskeyError):
            auth.login(_credential(b"cred-9", options["challenge"]))


class TestSessions:
    def test_unknown_and_empty_tokens_are_invalid(self, auth):
        assert auth.valid_session("") is False
        assert auth.valid_session(None) is False
        assert auth.valid_session("nope") is False

    def test_session_expires(self, auth, monkeypatch):
        token = auth.issue_session()
        now = passkey_auth.time.time()
        monkeypatch.setattr(passkey_auth.time, "time", lambda: now + 13 * 3600)
        assert auth.valid_session(token) is False

    def test_revoke(self, auth):
        token = auth.issue_session()
        auth.revoke(token)
        assert auth.valid_session(token) is False


def _app(auth: PasskeyAuth, api_key: str = API_KEY) -> FastAPI:
    app = FastAPI()
    app.state.api_key = api_key
    app.state.passkeys = auth
    app.include_router(passkey_router)
    app.add_middleware(AuthMiddleware, api_key=api_key, passkeys=auth)

    @app.get("/v1/models")
    async def models():
        return {"models": []}

    return app


class TestGate:
    def test_api_routes_need_key_or_session(self, auth):
        client = TestClient(_app(auth))
        assert client.get("/v1/models").status_code == 401
        assert (
            client.get(
                "/v1/models", headers={"Authorization": f"Bearer {API_KEY}"}
            ).status_code
            == 200
        )

    def test_session_token_opens_api(self, auth):
        token = auth.issue_session()
        client = TestClient(_app(auth))
        assert (
            client.get(
                "/v1/models", headers={"Authorization": f"Bearer {token}"}
            ).status_code
            == 200
        )

    def test_login_endpoints_stay_public(self, auth):
        client = TestClient(_app(auth))
        assert client.get("/v1/auth/status").status_code == 200
        # Refused for lack of a registered passkey, not for lack of a key.
        assert client.post("/v1/auth/login/options").status_code == 400

    def test_status_reports_login_state(self, auth):
        client = TestClient(_app(auth))
        status = client.get("/v1/auth/status").json()
        assert status["login_required"] is True
        assert status["authenticated"] is False
        assert status["passkeys_enabled"] is True
        assert status["passkey_count"] == 0

    def test_registration_refused_without_api_key(self, auth):
        client = TestClient(_app(auth, api_key=""))
        assert client.post("/v1/auth/register/options").status_code == 409

    def test_logout_revokes_session(self, auth):
        token = auth.issue_session()
        client = TestClient(_app(auth))
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/v1/auth/logout", headers=headers).status_code == 200
        assert client.get("/v1/models", headers=headers).status_code == 401
