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


logger = logging.getLogger(__name__)

HEALTH_PATH = "/health"


class IdleLock:
    """Merkt sich Aktivität und laufende Anfragen; ``timeout_seconds <= 0`` = aus."""

    def __init__(
        self, timeout_seconds: float, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.timeout_seconds = float(timeout_seconds)
        self._clock = clock
        self._last = clock()
        self.inflight = 0

    def touch(self) -> None:
        self._last = self._clock()

    def begin(self) -> None:
        self.inflight += 1
        self.touch()

    def end(self) -> None:
        self.inflight = max(0, self.inflight - 1)
        self.touch()

    def expired(self, now: float | None = None) -> bool:
        if self.timeout_seconds <= 0 or self.inflight > 0:
            return False
        now = self._clock() if now is None else now
        return now - self._last >= self.timeout_seconds


class IdleLockMiddleware:
    """Reines ASGI-Middleware: Anfragen und WebSockets zählen, solange sie laufen.

    ``GET /health`` zählt nicht. Die Zählung endet erst, wenn die Antwort
    (auch ein Stream) fertig ist oder ein Fehler auftritt.
    """

    def __init__(self, app, idle: IdleLock) -> None:  # noqa: ANN001
        self.app = app
        self._idle = idle

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] not in ("http", "websocket") or (
            scope["type"] == "http"
            and scope.get("method") == "GET"
            and scope.get("path") == HEALTH_PATH
        ):
            await self.app(scope, receive, send)
            return
        self._idle.begin()
        try:
            await self.app(scope, receive, send)
        finally:
            self._idle.end()


_WAIT_AND_LOCK = (
    "from openjarvis.security.idle_lock import _wait_and_lock;"
    "_wait_and_lock({pid}, started={started!r})"
)
LOG_NAME = "datalock-autolock.log"
WAIT_DEADLINE_SECONDS = 300.0


def _log_path():
    from openjarvis.core.paths import get_config_dir

    return get_config_dir() / LOG_NAME


def _log(status: str, message: str) -> None:
    try:
        path = _log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{status}\t{message}\n"
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > 200:
            path.write_text("\n".join(lines[-100:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def last_autolock_failure() -> str | None:
    """Letzter Eintrag des Auto-Sperr-Logs, falls er ein Fehler war."""
    try:
        lines = _log_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if not lines:
        return None
    parts = lines[-1].split("\t", 2)
    if len(parts) == 3 and parts[1] == "FEHLER":
        return f"{parts[0]}: {parts[2]}"
    return None


def _create_time(pid: int) -> float | None:
    try:
        import psutil

        return psutil.Process(pid).create_time()
    except Exception:
        return None


def _process_alive(pid: int, started: float | None) -> bool:
    """Lebt genau dieser Prozess noch (PID-Wiederverwendung und Zombies zählen nicht)?"""
    try:
        import psutil

        proc = psutil.Process(pid)
        if proc.status() == psutil.STATUS_ZOMBIE:
            return False
        return started is None or abs(proc.create_time() - started) < 1.0
    except ImportError:
        pass
    except Exception:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _server_running() -> bool:
    """Läuft (schon wieder) ein Server? Registrierung ODER offener Port."""
    try:
        from openjarvis.cli.daemon_cmd import _read_pid

        if _read_pid():
            return True
    except Exception:
        pass
    try:
        import socket

        from openjarvis.core.config import load_config

        cfg = load_config().server
        host = cfg.host if cfg.host not in ("0.0.0.0", "") else "127.0.0.1"
        with socket.create_connection((host, cfg.port), timeout=0.5):
            return True
    except Exception:
        return False


def _wait_and_lock(
    pid: int,
    *,
    started: float | None = None,
    tries: int = 120,
    deadline: float = WAIT_DEADLINE_SECONDS,
) -> bool:
    """Im abgelösten Prozess: auf Serverende warten, dann sperren. True = gesperrt.

    Regel: gesperrt wird nur, wenn (1) der alte Server innerhalb ``deadline``
    endet, (2) der Tresor nicht schon gesperrt ist und (3) vor JEDEM Versuch
    kein Server registriert ist bzw. am Port lauscht. Sonst Abbruch mit Logeintrag.
    Dauerhafte Fehler (DatalockError) werden nicht wiederholt, nur OSError.
    """
    from openjarvis.security import datalock

    end = time.monotonic() + deadline
    while _process_alive(pid, started):
        if time.monotonic() >= end:
            _log("FEHLER", f"Server (PID {pid}) ist nach {deadline:.0f} s noch aktiv; "
                           "Auto-Sperre abgebrochen, Daten bleiben entsperrt.")
            return False
        time.sleep(0.5)
    last = "unbekannt"
    for _ in range(tries):
        if datalock.is_locked():
            _log("OK", "Tresor war bereits gesperrt.")
            return True
        if _server_running():
            _log("FEHLER", "Ein Server läuft wieder; Auto-Sperre abgebrochen, "
                           "Daten bleiben entsperrt.")
            return False
        try:
            datalock.lock()
            _log("OK", "Tresor gesperrt.")
            return True
        except datalock.DatalockError as exc:
            _log("FEHLER", f"Sperren nicht möglich: {exc}")
            return False
        except OSError as exc:
            last = str(exc)
            time.sleep(1.0)
    _log("FEHLER", f"Dateien blieben belegt, Sperren aufgegeben: {last}")
    return False


_locker: subprocess.Popen | None = None


def _spawn_lock_after_exit() -> None:
    global _locker
    if _locker is not None and _locker.poll() is None:
        _locker.terminate()
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        kwargs["start_new_session"] = True
    pid = os.getpid()
    code = _WAIT_AND_LOCK.format(pid=pid, started=_create_time(pid))
    _locker = subprocess.Popen([sys.executable, "-c", code], **kwargs)


def schedule_lock_on_exit() -> bool:
    """Plant das Sperren nach Serverende; nur wenn der Tresor eingerichtet ist."""
    from openjarvis.security import datalock

    if not datalock.is_initialised():
        return False
    _spawn_lock_after_exit()
    return True


async def watch(
    idle: IdleLock,
    on_expired: Callable[[], None],
    *,
    interval: float = 5.0,
) -> None:
    """Hintergrund-Task: bei Ablauf Sperre planen und Server beenden.

    Läuft weiter, falls der Server trotzdem nicht endet: der Zähler wird neu
    gestartet, nach einer weiteren Leerlaufzeit folgt der nächste Versuch.
    """
    while True:
        await asyncio.sleep(interval)
        if not idle.expired():
            continue
        logger.warning("Inaktivität: Server fährt herunter, Daten werden gesperrt.")
        try:
            schedule_lock_on_exit()
            on_expired()
        except Exception:
            logger.exception("Auto-Sperre konnte nicht ausgelöst werden")
        idle.touch()


__all__ = [
    "IdleLock",
    "IdleLockMiddleware",
    "last_autolock_failure",
    "schedule_lock_on_exit",
    "watch",
]
