"""API key authentication middleware for the OpenJarvis server."""

from __future__ import annotations

import base64
import logging
import os
import secrets
from http.cookies import CookieError, SimpleCookie

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from openjarvis.security.idle_lock import (
    ACTIVE_WS_PATHS,
    SCOPE_AUTH_ACTIVE,
    SCOPE_AUTHENTICATED,
    is_background,
)

logger = logging.getLogger(__name__)

_WS_AUTH_PROTOCOL = "openjarvis.auth.v1"
_WS_KEY_PROTOCOL_PREFIX = "openjarvis.key.b64url."

SESSION_COOKIE = "oj_session"
# CSRF-Regel für Cookie-Anmeldung bei ändernden Methoden (siehe csrf_ok).
CSRF_HEADER = "X-OpenJarvis-CSRF"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _origin_matches_host(headers) -> bool:  # noqa: ANN001
    """Ohne Origin-Kopfzeile (kein Browser-Querzugriff) ok; sonst muss sie passen."""
    origin = headers.get("origin")
    if origin is None:
        return True
    # Nur der echte Host-Header zählt. X-Forwarded-Host ist vom Client fälschbar.
    host = headers.get("host") or ""
    netloc = origin.split("://", 1)[-1].rstrip("/")
    return bool(host) and "://" in origin and netloc.lower() == host.lower()


def csrf_ok(request) -> bool:  # noqa: ANN001
    """CSRF-Schutz für Cookie-Anmeldung bei POST/PUT/PATCH/DELETE.

    ``SameSite=Strict`` hält Browser schon davon ab, das Cookie bei
    Querseiten-Anfragen mitzusenden. Zusätzlich verlangen wir BEIDES: die
    eigene Kopfzeile ``X-OpenJarvis-CSRF: 1`` (kann eine fremde Seite ohne
    CORS-Freigabe nicht setzen) und, falls ein ``Origin`` mitkommt, dass er
    zum Host passt (fängt eine zu großzügige CORS-Konfiguration ab). Reine
    Bearer-Key-Clients sind nicht betroffen.
    """
    if request.method in _SAFE_METHODS:
        return True
    return request.headers.get(CSRF_HEADER) == "1" and _origin_matches_host(
        request.headers
    )


def _cookie_from_header(raw: str, name: str = SESSION_COOKIE) -> str:
    try:
        jar = SimpleCookie()
        jar.load(raw)
    except (CookieError, ValueError):
        return ""
    morsel = jar.get(name)
    return morsel.value if morsel else ""


def _api_keys_match(presented: str, expected: str) -> bool:
    """Compare API keys as bytes so non-ASCII values do not raise ``TypeError``."""
    try:
        presented_bytes = presented.encode("utf-8")
        expected_bytes = expected.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return secrets.compare_digest(presented_bytes, expected_bytes)


class AuthMiddleware(BaseHTTPMiddleware):
    """Validates ``Authorization: Bearer <key>`` on ``/v1/*`` and ``/api/*`` routes.

    Webhook routes and health checks are exempt — they use
    per-channel signature verification instead.
    """

    def __init__(
        self,
        app,
        api_key: str = "",
        sessions=None,
        passkeys=None,  # noqa: ANN001
    ) -> None:
        super().__init__(app)
        self._api_key = api_key or os.environ.get("OPENJARVIS_API_KEY", "")
        # Login aktiv: gültiges Sitzungs-Cookie gilt alternativ zum API-Key.
        self._sessions = sessions
        # Optional PasskeyAuth: a valid passkey session token also passes.
        self._passkeys = passkeys

    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        # Browser CORS preflights never carry Authorization, and rejecting
        # them here means they never reach CORSMiddleware to get
        # Access-Control-Allow-* headers, breaking cross-origin access
        # outright (#758). Do not exempt arbitrary OPTIONS requests: a real
        # preflight is identified by both headers required by the CORS protocol.
        if self._is_cors_preflight(request):
            return await call_next(request)
        # Für die Auto-Sperre: Nur angemeldete Anfragen zählen als Nutzung.
        request.scope[SCOPE_AUTH_ACTIVE] = True
        if self._sessions is not None and self._requires_auth(request.url.path):
            return await self._dispatch_with_login(request, call_next)
        if (
            self._api_key
            and self._requires_auth(request.url.path)
            and not self._is_public_auth(request.url.path)
        ):
            auth = request.headers.get("Authorization", "")
            if not auth:
                return JSONResponse(
                    {"detail": "Missing Authorization header"},
                    status_code=401,
                )
            scheme, _, token = auth.partition(" ")
            # Constant-time comparison to avoid leaking the key via timing.
            if scheme.lower() != "bearer" or not (
                _api_keys_match(token, self._api_key)
                or (self._passkeys is not None and self._passkeys.valid_session(token))
            ):
                return JSONResponse(
                    {"detail": "Invalid API key"},
                    status_code=401,
                )
            request.scope[SCOPE_AUTHENTICATED] = True
        return await call_next(request)

    async def _dispatch_with_login(self, request: Request, call_next):  # noqa: ANN001
        auth = request.headers.get("Authorization", "")
        if auth and self._api_key:
            scheme, _, token = auth.partition(" ")
            if scheme.lower() == "bearer" and _api_keys_match(token, self._api_key):
                request.scope[SCOPE_AUTHENTICATED] = True
                return await call_next(request)
        cookie = request.cookies.get(SESSION_COOKIE, "")
        # Hintergrundabfragen verlängern die Sitzung nicht (siehe idle_lock).
        if cookie and self._sessions.valid(
            cookie, touch=not is_background(request.scope)
        ):
            if not csrf_ok(request):
                return JSONResponse(
                    {"detail": "CSRF-Prüfung fehlgeschlagen"}, status_code=403
                )
            request.scope[SCOPE_AUTHENTICATED] = True
            return await call_next(request)
        return JSONResponse({"detail": "Anmeldung erforderlich"}, status_code=401)

    @staticmethod
    def _is_cors_preflight(request: Request) -> bool:
        return (
            request.method == "OPTIONS"
            and bool(request.headers.get("Origin"))
            and bool(request.headers.get("Access-Control-Request-Method"))
        )

    @staticmethod
    def _is_public_auth(path: str) -> bool:
        """Login must be reachable before a session exists (status, login steps)."""
        return path in (
            "/v1/auth/status",
            "/v1/auth/login/options",
            "/v1/auth/login/verify",
        )

    @staticmethod
    def _requires_auth(path: str) -> bool:
        """Protect API routes, metrics and API docs; leave the UI/health open.

        ``/metrics`` exposes request/token counters that should not be readable
        by unauthenticated clients, so it is gated alongside ``/v1`` and
        ``/api``. ``/health`` stays open for liveness probes.

        The OpenAPI schema and its viewers (``/openapi.json``, ``/docs``,
        ``/redoc``) are gated too: on an exposed deployment they hand an
        unauthenticated client a complete map of every route, parameter and
        payload shape — useful reconnaissance for probing the authenticated
        endpoints. This only applies when an API key is configured at all, so
        keyless local use is unchanged.
        """
        return (
            path.startswith("/v1/")
            or path.startswith("/api/")
            or path == "/metrics"
            or path.startswith("/metrics/")
            or path in ("/openapi.json", "/docs", "/redoc")
            or path.startswith("/docs/")
            or path.startswith("/redoc/")
        )


def generate_api_key() -> str:
    """Generate a new API key with ``oj_sk_`` prefix."""
    return f"oj_sk_{secrets.token_urlsafe(32)}"


def check_bind_safety(host: str, *, api_key: str, login_enabled: bool = False) -> None:
    """Refuse to bind non-loopback without an API key or an enabled login.

    Raises ``SystemExit`` if *host* is not a loopback address and
    *api_key* is empty.
    """
    import ipaddress
    import sys

    try:
        is_loop = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loop = host in ("localhost", "")

    if not is_loop and not api_key and not login_enabled:
        logger.error(
            "Binding to %s requires OPENJARVIS_API_KEY to be set. "
            "Run: jarvis auth generate-key",
            host,
        )
        sys.exit(1)


def _websocket_key_protocol(api_key: str) -> str:
    """Encode an API key as a browser-safe WebSocket protocol token."""
    try:
        encoded = base64.urlsafe_b64encode(api_key.encode("utf-8")).decode("ascii")
    except UnicodeEncodeError:
        return ""
    return f"{_WS_KEY_PROTOCOL_PREFIX}{encoded.rstrip('=')}"


def _offered_websocket_auth(websocket) -> tuple[str, str | None]:  # noqa: ANN001
    """Return the credential protocol and protocol to negotiate, if well formed.

    ASGI exposes the complete, flattened protocol offer in ``scope``. Reading
    it avoids ambiguity from repeated ``Sec-WebSocket-Protocol`` header fields.
    Exactly one stable protocol marker and one encoded credential are required.
    """
    offered = getattr(websocket, "scope", {}).get("subprotocols", [])
    if not isinstance(offered, (list, tuple)) or len(offered) != 2:
        return "", None
    if offered.count(_WS_AUTH_PROTOCOL) != 1:
        return "", None
    credentials = [
        protocol
        for protocol in offered
        if isinstance(protocol, str) and protocol != _WS_AUTH_PROTOCOL
    ]
    if len(credentials) != 1 or not credentials[0].startswith(_WS_KEY_PROTOCOL_PREFIX):
        return "", None
    if credentials[0] == _WS_KEY_PROTOCOL_PREFIX:
        return "", None
    return credentials[0], _WS_AUTH_PROTOCOL


def _login_sessions(websocket):  # noqa: ANN001
    state = getattr(getattr(websocket, "app", None), "state", None)
    return getattr(state, "login_sessions", None)


def _session_cookie_valid(websocket, sessions) -> bool:  # noqa: ANN001
    """Sitzungs-Cookie aus den Handshake-Kopfzeilen; Origin muss zum Host passen.

    Browser setzen bei WebSockets immer ``Origin``; ohne diese Prüfung könnte
    eine fremde Seite (Cross-Site WebSocket Hijacking) das Cookie nutzen.
    """
    headers = websocket.headers
    token = _cookie_from_header(headers.get("cookie", ""))
    if not token or not _origin_matches_host(headers):
        return False
    # Nur der Chat zählt als Nutzung; das Ereignis-Abo verbindet sich von selbst neu.
    path = getattr(websocket, "scope", {}).get("path")
    return sessions.valid(token, touch=path in ACTIVE_WS_PATHS)


def authenticate_websocket(
    websocket,  # noqa: ANN001
    expected_key: str,
    session_valid=None,  # noqa: ANN001
) -> tuple[bool, str | None]:
    """Authenticate a WebSocket and return its negotiated auth subprotocol.

    Programmatic clients can send ``Authorization: Bearer <key>``. Browser
    clients, which cannot set that header, offer ``openjarvis.auth.v1`` plus a
    marked, unpadded base64url encoding of the UTF-8 key. The encoding only
    makes the credential valid subprotocol syntax; it does not make it secret.
    """
    credential_protocol, selected_protocol = _offered_websocket_auth(websocket)

    sessions = _login_sessions(websocket)

    # Match AuthMiddleware's local, keyless behavior. If a stale client still
    # offers a well-formed auth protocol, negotiate it so the browser does not
    # fail an otherwise allowed handshake.
    if not expected_key and sessions is None:
        return True, selected_protocol

    if sessions is not None and _session_cookie_valid(websocket, sessions):
        return True, selected_protocol
    if not expected_key:
        return False, selected_protocol

    auth = websocket.headers.get("authorization", "")
    scheme, _, header_token = auth.partition(" ")
    header_valid = scheme.lower() == "bearer" and _api_keys_match(
        header_token, expected_key
    )

    expected_protocol = _websocket_key_protocol(expected_key)
    protocol_valid = bool(credential_protocol and expected_protocol) and (
        _api_keys_match(credential_protocol, expected_protocol)
    )
    if session_valid is not None:
        # Passkey session tokens travel the same two ways as the API key.
        if session_valid(header_token) or (
            credential_protocol.startswith(_WS_KEY_PROTOCOL_PREFIX)
            and session_valid(_decode_protocol_token(credential_protocol))
        ):
            return True, selected_protocol
    return header_valid or protocol_valid, selected_protocol


def _decode_protocol_token(credential_protocol: str) -> str:
    """Return the token inside an ``openjarvis.key.b64url.<token>`` protocol, or ""."""
    encoded = credential_protocol[len(_WS_KEY_PROTOCOL_PREFIX) :]
    try:
        padded = encoded + "=" * (-len(encoded) % 4)
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except (ValueError, UnicodeError):
        return ""


def passkey_session_check(websocket):  # noqa: ANN001
    """Return the passkey session validator of this app, or None if there is none."""
    passkeys = getattr(getattr(websocket, "app", None), "state", None)
    passkeys = getattr(passkeys, "passkeys", None)
    return passkeys.valid_session if passkeys is not None else None


def websocket_authorized(websocket, expected_key: str) -> bool:  # noqa: ANN001
    """Return ``True`` if a WebSocket connection presents the expected key.

    ``AuthMiddleware`` is a ``BaseHTTPMiddleware`` and never sees WebSocket
    upgrade requests, so streaming endpoints must check the token themselves
    in the handshake before calling ``websocket.accept()``.

    When *expected_key* is empty, authentication is disabled (the loopback /
    local-only default, matching :class:`AuthMiddleware`) and all connections
    are allowed. See :func:`authenticate_websocket` for the supported
    credential transports. URL query parameters are deliberately not accepted
    because request targets commonly appear in access logs and browser history.
    """
    return authenticate_websocket(websocket, expected_key)[0]
