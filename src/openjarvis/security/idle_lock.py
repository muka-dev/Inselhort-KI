"""Auto-Sperre bei Inaktivität.

Der Server hält SQLite-Dateien offen; unter Windows lassen sie sich dann nicht
verschlüsseln. Deshalb sperrt der Leerlauf nicht im laufenden Prozess: Der
Server fährt sauber herunter und startet unmittelbar davor einen kurzen,
abgelösten Prozess, der auf das Ende des Servers wartet und dann
``datalock.lock()`` ausführt (mit Wiederholungen, falls Dateien noch belegt sind).
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import time
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

HEALTH_PATH = "/health"


class IdleLock:
    """Merkt sich die letzte Aktivität; ``timeout_seconds <= 0`` = aus."""

    def __init__(
        self, timeout_seconds: float, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.timeout_seconds = float(timeout_seconds)
        self._clock = clock
        self._last = clock()

    def touch(self) -> None:
        self._last = self._clock()

    def expired(self, now: float | None = None) -> bool:
        if self.timeout_seconds <= 0:
            return False
        now = self._clock() if now is None else now
        return now - self._last >= self.timeout_seconds


class IdleLockMiddleware(BaseHTTPMiddleware):
    """Jede Anfrage außer ``GET /health`` zählt als Aktivität."""

    def __init__(self, app, idle: IdleLock) -> None:  # noqa: ANN001
        super().__init__(app)
        self._idle = idle

    async def dispatch(self, request, call_next):  # noqa: ANN001
        if not (request.method == "GET" and request.url.path == HEALTH_PATH):
            self._idle.touch()
        return await call_next(request)


_WAIT_AND_LOCK = (
    "from openjarvis.security.idle_lock import _wait_and_lock;"
    "_wait_and_lock({pid})"
)


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _wait_and_lock(pid: int, *, tries: int = 120) -> None:
    """Läuft im abgelösten Prozess: auf Serverende warten, dann sperren."""
    from openjarvis.security import datalock

    while _pid_alive(pid):
        time.sleep(0.5)
    for _ in range(tries):
        try:
            datalock.lock()
            return
        except Exception:  # Dateien evtl. noch belegt: erneut versuchen
            time.sleep(1.0)


def _spawn_lock_after_exit() -> None:
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(
        [sys.executable, "-c", _WAIT_AND_LOCK.format(pid=os.getpid())], **kwargs
    )


def schedule_lock_on_exit() -> bool:
    """Plant das Sperren nach Serverende; nur wenn der Tresor eingerichtet ist."""
    from openjarvis.security import datalock

    if not (datalock._dir(None) / datalock.KEY_FILE).exists():
        return False
    _spawn_lock_after_exit()
    return True


async def watch(
    idle: IdleLock,
    on_expired: Callable[[], None],
    *,
    interval: float = 5.0,
) -> None:
    """Hintergrund-Task: bei Ablauf Sperre planen und Server beenden."""
    while True:
        await asyncio.sleep(interval)
        if idle.expired():
            logger.warning("Inaktivität: Server fährt herunter, Daten werden gesperrt.")
            try:
                schedule_lock_on_exit()
            except Exception:
                logger.exception("Auto-Sperre konnte nicht geplant werden")
                return  # lieber weiterlaufen als ungesperrt/halb beenden
            on_expired()
            return


__all__ = ["IdleLock", "IdleLockMiddleware", "schedule_lock_on_exit", "watch"]
