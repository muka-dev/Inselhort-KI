"""Sitzungen und Fehlversuchs-Sperre für den Login (nur im Speicher).

Sitzungen überleben keinen Neustart (gewollt). Gespeichert wird nur der
SHA-256 des Tokens, der Klartext-Token existiert nur im Cookie des Browsers.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from typing import Callable

SESSION_HOURS = 8
IDLE_MINUTES = 30
MAX_FAILURES = 5
LOCKOUT_SECONDS = 300
# Fehlversuche verfallen, wenn länger als so viele Sekunden keiner mehr kam.
FAILURE_WINDOW_SECONDS = 900
_MAX_THROTTLE_ENTRIES = 10_000


def _digest(token: object) -> str | None:
    if not isinstance(token, str) or not token:
        return None
    try:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
    except UnicodeEncodeError:
        return None


class SessionStore:
    def __init__(
        self,
        *,
        session_seconds: float = SESSION_HOURS * 3600,
        idle_seconds: float = IDLE_MINUTES * 60,
        clock: Callable[[], float] = time.time,
        epoch: Callable[[str], int | None] | None = None,
    ) -> None:
        self.session_seconds = session_seconds
        self.idle_seconds = idle_seconds
        self._clock = clock
        # Liefert die Sitzungs-Epoche eines Kontos (siehe accounts.session_epoch).
        # Ändert sie sich, sind alle älteren Sitzungen dieses Kontos ungültig.
        self._epoch = epoch
        self._lock = threading.Lock()
        self._sessions: dict[str, dict] = {}

    def _epoch_for(self, username: str) -> int | None:
        return 0 if self._epoch is None else self._epoch(username)

    def _now(self, now: float | None) -> float:
        return self._clock() if now is None else now

    def _prune(self, now: float) -> None:
        dead = [
            k
            for k, s in self._sessions.items()
            if now - s["created"] > self.session_seconds
            or now - s["last"] > self.idle_seconds
        ]
        for k in dead:
            del self._sessions[k]

    def create(self, username: str, *, now: float | None = None) -> str:
        now = self._now(now)
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._prune(now)
            self._sessions[_digest(token)] = {
                "user": username,
                "created": now,
                "last": now,
                "epoch": self._epoch_for(username),
            }
        return token

    def _lookup(self, token: object, now: float, touch: bool) -> dict | None:
        key = _digest(token)
        if key is None:
            return None
        with self._lock:
            s = self._sessions.get(key)
            if s is None:
                return None
            if (
                now - s["created"] > self.session_seconds
                or now - s["last"] > self.idle_seconds
            ):
                del self._sessions[key]
                return None
            current = self._epoch_for(s["user"])
            if current is None or s.get("epoch") != current:
                del self._sessions[key]  # Passwort oder 2FA geändert
                return None
            if touch:
                s["last"] = now
            return dict(s)

    def valid(
        self, token: object, *, now: float | None = None, touch: bool = True
    ) -> bool:
        """Gültig? Setzt dabei die Leerlauf-Uhr zurück (außer ``touch=False``)."""
        return self._lookup(token, self._now(now), touch) is not None

    def username_for(self, token: object, *, now: float | None = None) -> str | None:
        s = self._lookup(token, self._now(now), False)
        return s["user"] if s else None

    def revoke(self, token: object) -> None:
        key = _digest(token)
        if key is not None:
            with self._lock:
                self._sessions.pop(key, None)

    def revoke_all_for(self, username: str) -> None:
        with self._lock:
            for k in [k for k, s in self._sessions.items() if s["user"] == username]:
                del self._sessions[k]


class LoginThrottle:
    """5 Fehlversuche je Benutzername sperren für 300 s (auch unbekannte Namen)."""

    def __init__(
        self,
        *,
        max_failures: int = MAX_FAILURES,
        lockout_seconds: float = LOCKOUT_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._state: dict[str, dict] = {}

    def _now(self, now: float | None) -> float:
        return self._clock() if now is None else now

    def locked_for(self, username: str, *, now: float | None = None) -> int:
        """Restsekunden der Sperre, sonst 0."""
        now = self._now(now)
        with self._lock:
            s = self._state.get(username)
            if s and s["until"] > now:
                return int(s["until"] - now)
        return 0

    def reserve(self, username: str, *, now: float | None = None) -> int:
        """Versuch VOR dem Hashen buchen. Gibt Restsekunden der Sperre zurück
        (dann wurde nicht gebucht), sonst 0. Erfolg danach: ``reset``.

        Atomar unter der Sperre, damit parallele Anfragen die Grenze nicht
        überschreiten können.
        """
        now = self._now(now)
        with self._lock:
            s = self._state.get(username)
            if s and s["until"] > now:
                return int(s["until"] - now)
        self.fail(username, now=now)
        return 0

    def fail(self, username: str, *, now: float | None = None) -> None:
        now = self._now(now)
        with self._lock:
            if len(self._state) >= _MAX_THROTTLE_ENTRIES:
                self._state = {k: v for k, v in self._state.items() if v["until"] > now}
            s = self._state.setdefault(
                username, {"count": 0, "until": 0.0, "last": 0.0}
            )
            if s["until"] <= now and s["until"] != 0.0:
                s["count"], s["until"] = 0, 0.0
            if now - s.get("last", 0.0) > FAILURE_WINDOW_SECONDS:
                s["count"] = 0  # alte Fehlversuche zählen nicht mehr mit
            s["last"] = now
            s["count"] += 1
            if s["count"] >= self.max_failures:
                s["count"] = 0
                s["until"] = now + self.lockout_seconds

    def reset(self, username: str) -> None:
        with self._lock:
            self._state.pop(username, None)
