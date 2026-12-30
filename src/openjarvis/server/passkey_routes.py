"""HTTP endpoints for passkey login (/v1/auth/*).

Login endpoints (status, login options, login verify) are public. Everything
else needs the API key or a passkey session, enforced by AuthMiddleware. The
API key is also the recovery path: after a lost security key, sign in with it
and register a new passkey. Registration is refused without an API key,
because then nothing could recover a lost key.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from openjarvis.server.auth_middleware import _api_keys_match
from openjarvis.server.passkey_auth import PasskeyAuth, PasskeyError

router = APIRouter(prefix="/v1/auth", tags=["auth"])


class _RegisterVerify(BaseModel):
    credential: Dict[str, Any]
    label: str = ""


class _LoginVerify(BaseModel):
    credential: Dict[str, Any]


def _passkeys(request: Request) -> PasskeyAuth:
    passkeys = getattr(request.app.state, "passkeys", None)
    if passkeys is None:
        raise HTTPException(status_code=503, detail="Passkeys sind nicht verfügbar.")
    return passkeys


def _bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" else ""


def _refuse(exc: PasskeyError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/status")
async def auth_status(request: Request) -> Dict[str, Any]:
    """Tell the login screen what to show. Reveals no secrets."""
    passkeys = _passkeys(request)
    api_key = getattr(request.app.state, "api_key", "")
    token = _bearer(request)
    gate_on = bool(api_key)
    authenticated = (
        not gate_on or _api_keys_match(token, api_key) or passkeys.valid_session(token)
    )
    return {
        "passkeys_enabled": passkeys.enabled,
        "passkey_count": len(passkeys.store.all()),
        "api_key_set": bool(api_key),
        "login_required": gate_on,
        "authenticated": authenticated,
    }


@router.post("/register/options")
async def register_options(request: Request) -> Dict[str, Any]:
    passkeys = _passkeys(request)
    if getattr(request.app.state, "login_sessions", None) is not None:
        raise HTTPException(
            status_code=409,
            detail="Passkeys sind mit Passwort-Anmeldung noch nicht nutzbar.",
        )
    if not getattr(request.app.state, "api_key", ""):
        raise HTTPException(
            status_code=409,
            detail=(
                "Bitte zuerst einen API-Schlüssel setzen. Er ist der "
                "Wiederherstellungsweg, falls ein Sicherheitsschlüssel verloren geht."
            ),
        )
    try:
        return passkeys.registration_options()
    except PasskeyError as exc:
        raise _refuse(exc) from exc


@router.post("/register/verify")
async def register_verify(body: _RegisterVerify, request: Request) -> Dict[str, str]:
    passkeys = _passkeys(request)
    try:
        return passkeys.register(body.credential, body.label)
    except PasskeyError as exc:
        raise _refuse(exc) from exc


@router.post("/login/options")
async def login_options(request: Request) -> Dict[str, Any]:
    try:
        return _passkeys(request).login_options()
    except PasskeyError as exc:
        raise _refuse(exc) from exc


@router.post("/login/verify")
async def login_verify(body: _LoginVerify, request: Request) -> Dict[str, str]:
    try:
        token = _passkeys(request).login(body.credential)
    except PasskeyError as exc:
        raise _refuse(exc) from exc
    return {"token": token}


@router.delete("/passkeys/{credential_id}")
async def remove_passkey(credential_id: str, request: Request) -> Dict[str, bool]:
    if not _passkeys(request).remove(credential_id):
        raise HTTPException(status_code=404, detail="Passkey nicht gefunden.")
    return {"removed": True}


@router.get("/passkeys")
async def list_passkeys(request: Request) -> Dict[str, Any]:
    entries = _passkeys(request).store.all()
    return {
        "passkeys": [
            {"id": c["id"], "label": c["label"], "created": c["created"]}
            for c in entries
        ]
    }


@router.post("/logout")
async def logout(request: Request) -> Dict[str, bool]:
    _passkeys(request).revoke(_bearer(request))
    return {"ok": True}
