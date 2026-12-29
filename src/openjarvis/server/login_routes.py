"""Login-Routen: Passwort + TOTP (oder Wiederherstellungscode) → Sitzungs-Cookie.

Die Fehlermeldung ist für falschen Benutzer, falsches Passwort und falschen
Code identisch. Die Sperre (5 Fehlversuche je Benutzername, 300 s) wird VOR dem
Passwort-Hashing geprüft, damit Gesperrte keine Rechenlast erzeugen.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Iterable

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from openjarvis.core.paths import get_config_dir
from openjarvis.security import accounts, totp
from openjarvis.security.sessions import LoginThrottle, SessionStore
from openjarvis.server.auth_middleware import SESSION_COOKIE, csrf_ok

logger = logging.getLogger(__name__)

FAIL_MESSAGE = "Anmeldung fehlgeschlagen."
LOCK_MESSAGE = "Zu viele Fehlversuche. Bitte später erneut versuchen."
_MAX_BODY_FIELD = 4096

router = APIRouter()


def totp_state_file(username: str):
    """Je Benutzer eigene 2FA-Datei; der Name ist durch ``valid_username`` geprüft."""
    return get_config_dir() / f"totp-{username}.json"


def _clock(request: Request) -> float:
    return request.app.state.login_clock()


def _fail(status: int = 401, message: str = FAIL_MESSAGE, **headers: str):
    return JSONResponse({"detail": message}, status_code=status, headers=headers)


def _is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    # X-Forwarded-Proto nur von einem ausdrücklich vertrauten Proxy glauben.
    peer = request.client.host if request.client else ""
    if peer not in request.app.state.login_trusted_proxies:
        return False
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return proto == "https"


def _normalize_code(code: str) -> str:
    return code.strip().replace(" ", "")


def _check_second_factor(username: str, code: str, now: float) -> bool:
    """TOTP (6 Ziffern) oder Wiederherstellungscode (10 Hex-Zeichen)."""
    state = totp_state_file(username)
    compact = _normalize_code(code)
    try:
        if len(compact) == totp.TOTP_DIGITS and compact.isascii() and compact.isdigit():
            totp.verify(state, compact, now=now)
        else:
            totp.use_recovery_code(state, compact, now=now)
    except totp.TotpError:
        return False
    return True


_DUMMY_SECRET = "JBSWY3DPEHPK3PXP"  # nur zum Rechnen, kein echtes Geheimnis


def _dummy_second_factor(now: float) -> None:
    totp.totp_now(_DUMMY_SECRET, now)


@router.post("/auth/login")
async def login(request: Request):
    # Ohne diese Prüfung könnte eine fremde Seite per text/plain-Formular ohne
    # CORS-Preflight Anmeldeversuche absetzen.
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype != "application/json":
        return _fail(415, "Nur application/json erlaubt.")
    try:
        body: Any = await request.json()
    except Exception:  # noqa: BLE001 - kaputter Body
        return _fail(400, "Ungültige Anfrage.")
    if not isinstance(body, dict):
        return _fail(400, "Ungültige Anfrage.")

    def _text(key: str) -> str:
        v = body.get(key)
        return v[:_MAX_BODY_FIELD] if isinstance(v, str) else ""

    username, password, code = _text("username"), _text("password"), _text("code")
    now = _clock(request)
    throttle: LoginThrottle = request.app.state.login_throttle
    # Schlüssel der Sperre: Benutzername; ungültige Namen teilen sich einen Eimer,
    # damit der Speicher nicht mit Zufallsnamen wächst.
    key = username if accounts.valid_username(username) else "\0ungültig"
    # Zweite Grenze je Absender-IP (8 Fehlversuche), damit das Ausprobieren vieler
    # Namen nicht unbegrenzt läuft. Hinter einem Proxy teilen sich alle Nutzer eine IP.
    ip_key = "ip:" + (request.client.host if request.client else "?")
    ip_throttle: LoginThrottle = request.app.state.login_ip_throttle
    ip_remaining = ip_throttle.reserve(ip_key, now=now)
    if ip_remaining:
        return _fail(429, LOCK_MESSAGE, **{"Retry-After": str(ip_remaining)})

    # Versuch VOR dem Hashen buchen (atomar), bei Sperre sofort 429.
    remaining = throttle.reserve(key, now=now)
    if remaining:
        return _fail(429, LOCK_MESSAGE, **{"Retry-After": str(remaining)})

    # scrypt blockiert ~100 ms und 32 MiB: aus der Ereignisschleife auslagern
    # und die Zahl gleichzeitiger Hashes begrenzen.
    async with request.app.state.login_hash_sem:
        ok = await run_in_threadpool(accounts.check_password, username, password)
        if ok:
            ok = await run_in_threadpool(_check_second_factor, username, code, now)
        else:
            # Gleiche Rechenarbeit wie bei richtigem Passwort, sonst verrät die
            # Antwortzeit, ob das Passwort stimmte.
            await run_in_threadpool(_dummy_second_factor, now)
    if not ok:
        return _fail()

    throttle.reset(key)
    ip_throttle.reset(ip_key)
    sessions: SessionStore = request.app.state.login_sessions
    token = sessions.create(username, now=now)
    # Nur die erfolgreiche Anmeldung zählt für die Auto-Sperre, nie ein Fehlversuch.
    idle = getattr(request.app.state, "idle_lock", None)
    if idle is not None:
        idle.touch()
    response = JSONResponse({"username": username})
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(sessions.session_seconds),
        httponly=True,
        samesite="strict",
        secure=_is_https(request),
        path="/",
    )
    return response


@router.post("/auth/logout")
async def logout(request: Request):
    if not csrf_ok(request):
        return _fail(403, "CSRF-Prüfung fehlgeschlagen")
    sessions: SessionStore = request.app.state.login_sessions
    sessions.revoke(request.cookies.get(SESSION_COOKIE, ""))
    response = JSONResponse({"ok": True})
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict")
    return response


@router.get("/auth/status")
async def status(request: Request):
    sessions: SessionStore = request.app.state.login_sessions
    token = request.cookies.get(SESSION_COOKIE, "")
    # Nur Auskunft: verlängert die Sitzung nicht.
    valid = bool(token) and sessions.valid(token, now=_clock(request), touch=False)
    return {
        "login_enabled": True,
        "authenticated": valid,
        "username": (
            sessions.username_for(token, now=_clock(request)) if valid else None
        ),
    }


def install_login(
    app: FastAPI,
    *,
    session_hours: float = 8,
    idle_minutes: float = 30,
    clock: Callable[[], float] | None = None,
    trusted_proxies: Iterable[str] = (),
) -> SessionStore:
    """Sitzungsspeicher, Sperre und Routen an die App hängen."""
    clock = clock or time.time
    store = SessionStore(
        session_seconds=float(session_hours) * 3600,
        idle_seconds=float(idle_minutes) * 60,
        clock=clock,
        epoch=accounts.session_epoch,
    )
    app.state.login_sessions = store
    app.state.login_throttle = LoginThrottle(clock=clock)
    app.state.login_ip_throttle = LoginThrottle(max_failures=8, clock=clock)
    app.state.login_trusted_proxies = frozenset(trusted_proxies)
    app.state.login_clock = clock
    app.state.login_hash_sem = asyncio.Semaphore(2)
    app.include_router(router)
    return store
