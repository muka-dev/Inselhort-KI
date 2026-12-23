"""Lebenslauf des Servers gegenüber dem Datentresor.

* ``prepare_start``: vor dem Öffnen der ersten Datenbank die Marke
  ``server-running.json`` schreiben, ein unsauberes Ende des Vorgängers oder
  fremde Hardware erkennen und dann sperren statt starten.
* ``watch``: bei Leerlauf den Server sauber beenden (nur mit Tresor).
* ``finish_server``: nach dem Ende die Datenbanken schließen und im selben
  Prozess sperren (Leerlauf oder ``[security] lock_on_exit``). Ist noch etwas
  belegt (unter Windows z. B. das eigene ``server.log``), holt ein kurzer
  abgelöster Prozess das nach dem Prozessende nach.

Die Marke bleibt liegen, bis wirklich alles gesperrt ist: Misslingt das Sperren,
hält der nächste Start das für ein unsauberes Ende und sperrt zuerst.
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import json
import logging
import os
import signal
import sqlite3
import subprocess
import sys
import time
from typing import Callable

logger = logging.getLogger(__name__)

# Lesen des Zustands ist keine Nutzung. Die Desktop-App fragt die Statuswerte aus
# Rust heraus ab und kann diese Abfragen nicht als Hintergrund kennzeichnen.
QUIET_PATHS = (
    "/health",
    "/auth/status",
    "/v1/agents",
    "/v1/learning/policy",
    "/v1/learning/stats",
    "/v1/memory/stats",
    "/v1/models",
    "/v1/savings",
    "/v1/speech/health",
    "/v1/telemetry/energy",
    "/v1/telemetry/stats",
    "/v1/traces",
)
# Von der Oberfläche an Hintergrundabfragen gesetzt. Der Server glaubt der Angabe
# ohne Prüfung, weil sie nur verkürzen kann: Ohne Kopfzeile zählt jede Anfrage.
BACKGROUND_HEADER = "x-openjarvis-background"
WATCH_INTERVAL = 5.0
# Passive Ereignis-Abos bleiben dauerhaft offen und dürfen den Leerlauf nicht
# verhindern. WebSockets zählen nur auf der Positivliste (Chat-Stream).
ACTIVE_WS_PATHS = ("/v1/chat/stream",)
# Vom AuthMiddleware in den ASGI-Scope geschrieben: "Anmeldung ist aktiv" (Schlüssel
# oder Login konfiguriert) und "diese Anfrage wurde angemeldet". Ohne AuthMiddleware
# (Standardinstallation nur auf Loopback, weder Login noch API-Key) gibt es keine
# angemeldete Anfrage; dort zählt weiterhin jede Anfrage als Nutzung.
SCOPE_AUTH_ACTIVE = "openjarvis.auth_active"
SCOPE_AUTHENTICATED = "openjarvis.authenticated"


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


def is_background(scope) -> bool:  # noqa: ANN001
    """Hat der Client die Anfrage als Hintergrundabfrage gekennzeichnet?"""
    name = BACKGROUND_HEADER.encode("ascii")
    return any(k.lower() == name and v == b"1" for k, v in scope.get("headers") or ())


class IdleLockMiddleware:
    """Reines ASGI-Middleware: Anfragen und WebSockets zählen, solange sie laufen.

    ``QUIET_PATHS`` und Hintergrundabfragen zählen nicht. Ist eine Anmeldung
    aktiv, zählen nur angemeldete HTTP-Anfragen (Sitzungs-Cookie oder API-Key auf
    geschützten Pfaden); offene Pfade wie ``/`` oder ``/auth/login`` und abgewiesene
    Anfragen zählen nicht. Ein WebSocket zählt erst, nachdem der Handler ihn nach
    der Anmeldung angenommen hat. Eine erfolgreiche Anmeldung zählt in der
    Login-Route. Die Zählung endet erst, wenn die Antwort (auch ein Stream) fertig
    ist oder ein Fehler auftritt.
    """

    def __init__(self, app, idle: IdleLock) -> None:  # noqa: ANN001
        self.app = app
        self._idle = idle

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        kind = scope["type"]
        path = scope.get("path")
        if (
            kind not in ("http", "websocket")
            or (kind == "http" and scope.get("method") == "GET" and path in QUIET_PATHS)
            or is_background(scope)
            or (kind == "websocket" and path not in ACTIVE_WS_PATHS)
            or (
                kind == "http"
                and scope.get(SCOPE_AUTH_ACTIVE)
                and not scope.get(SCOPE_AUTHENTICATED)
            )
        ):
            await self.app(scope, receive, send)
            return
        if kind == "websocket":
            await self._websocket(scope, receive, send)
            return
        self._idle.begin()
        try:
            await self.app(scope, receive, send)
        finally:
            self._idle.end()

    async def _websocket(self, scope, receive, send) -> None:  # noqa: ANN001
        """Zählen ab ``websocket.accept``; die Handler nehmen erst nach Anmeldung an."""
        counting = False

        async def counting_send(message) -> None:  # noqa: ANN001
            nonlocal counting
            if message.get("type") == "websocket.accept" and not counting:
                counting = True
                self._idle.begin()
            await send(message)

        try:
            await self.app(scope, receive, counting_send)
        finally:
            if counting:
                self._idle.end()


_WAIT_AND_LOCK = (
    "from openjarvis.security.idle_lock import _wait_and_lock;"
    "_wait_and_lock({pid}, started={started!r})"
)
MARKER_NAME = "server-running.json"
LOG_NAME = "datalock-autolock.log"
WAIT_DEADLINE_SECONDS = 300.0
RETRY_SECONDS = 600.0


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
    """Lebt genau dieser Prozess noch (PID-Wiederverwendung/Zombie zählt nicht)?"""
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


def _marker_path():
    from openjarvis.core.paths import get_config_dir

    return get_config_dir() / MARKER_NAME


def write_server_marker(host: str, port: int) -> bool:
    """Von ``serve`` beim Start: PID, Startzeit und Adresse dieses Servers.

    True = Marke geschrieben, False = nicht schreibbar (siehe ``register_server``).
    """
    pid = os.getpid()
    try:
        path = _marker_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {"pid": pid, "started": _create_time(pid), "host": host, "port": port}
            ),
            encoding="utf-8",
        )
        os.replace(tmp, path)
    except OSError:
        logger.debug("Server-Marker nicht schreibbar", exc_info=True)
        return False
    return True


def register_server(host: str, port: int) -> None:
    """Marke schreiben; bei eingerichtetem Tresor ohne Marke nicht starten.

    Ohne Marke könnte der Auto-Sperr-Prozess diesen Server nicht erkennen und
    unter ihm sperren (Datenverlust). Ohne Tresor wird nie gesperrt, dann genügt
    ein Hinweis im Log.
    """
    if write_server_marker(host, port):
        return
    from openjarvis.security import datalock

    if datalock.is_initialised():
        print(
            f"Fehler: {MARKER_NAME} ist nicht schreibbar ({_marker_path()}). "
            "Ohne diese Datei kann die Auto-Sperre nicht erkennen, dass der Server "
            "läuft. Bitte Rechte des Konfigurationsordners prüfen und neu starten.",
            file=sys.stderr,
        )
        raise SystemExit(1)


def _read_marker() -> dict:
    """Inhalt der Marke; {} = keine Marke, {"pid": 0} = da, aber unlesbar."""
    try:
        data = json.loads(_marker_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data else {"pid": 0}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {"pid": 0}


def _marker_alive(m: dict) -> bool:
    pid = m.get("pid")
    return bool(pid) and _process_alive(pid, m.get("started"))


def clear_server_marker(pid: int | None = None) -> None:
    """Beim sauberen Ende: nur die eigene Marke (oder die von ``pid``) entfernen."""
    if _read_marker().get("pid") == (os.getpid() if pid is None else pid):
        with contextlib.suppress(OSError):
            _marker_path().unlink(missing_ok=True)


def unclean_end() -> bool:
    """Liegt die Marke eines Servers da, der nicht mehr läuft?"""
    m = _read_marker()
    return bool(m) and not _marker_alive(m)


def clear_stale_marker() -> None:
    """Nach vollständigem Sperren oder Entsperren: Marke eines toten Servers weg."""
    if unclean_end():
        with contextlib.suppress(OSError):
            _marker_path().unlink(missing_ok=True)


def _server_running(old_pid: int | None = None) -> bool:
    """Läuft (schon wieder) ein OpenJarvis-Server mit DIESEM Konfigurationsordner?

    Zählt als "läuft": (1) Marker mit lebender, vom alten Server verschiedener
    PID und passender Startzeit, (2) in server.json registrierter Daemon.
    Es wird bewusst kein Port geprüft: Jeder ``serve`` schreibt die Marke, und ein
    fremdes Programm auf dem Port darf das Sperren nicht verhindern.
    """
    m = _read_marker()
    if m.get("pid") != old_pid and _marker_alive(m):
        return True
    try:
        from openjarvis.cli.daemon_cmd import _read_pid

        pid = _read_pid()
        return bool(pid) and pid != old_pid
    except Exception:
        return False


def assert_no_server(old_pid: int | None = None) -> None:
    """Für ``datalock.lock(before=…)``: unter einem laufenden Server nie sperren."""
    from openjarvis.security.datalock import DatalockError

    if _server_running(old_pid):
        raise DatalockError(
            "Ein Server läuft mit diesem Konfigurationsordner. Es wurde nichts "
            "gesperrt. Bitte zuerst beenden ('jarvis stop' oder Strg+C)."
        )


def prepare_start(host: str | None = None, port: int = 0) -> None:
    """Vor dem Öffnen der ersten Datenbank: Marke schreiben, Startsperre prüfen.

    Unter der Tresor-Sperre, damit ``datalock lock`` und Serverstart sich nicht
    überholen. Wird der Start verweigert, verschwindet die Marke wieder, außer
    es liegt noch Klartext da: Dann muss auch der nächste Start zuerst sperren.
    Ohne ``host`` (``jarvis start``) wird nur geprüft, keine Marke geschrieben.
    """
    from openjarvis.core.paths import get_config_dir
    from openjarvis.security import datalock

    if not datalock.is_initialised() and not datalock.is_locked():
        if host is not None:
            register_server(host, port)
        return
    try:
        with datalock.vault_lock(get_config_dir()):
            m = _read_marker()
            if m and m.get("pid") != os.getpid() and _marker_alive(m):
                raise datalock.DatalockError(
                    f"Es läuft bereits ein Server (PID {m['pid']}) mit diesem "
                    "Konfigurationsordner."
                )
            # Startzeit mitprüfen: Im Container hat jeder Server dieselbe PID.
            unclean = bool(m) and not _marker_alive(m)
            if host is not None:
                register_server(host, port)
            try:
                datalock.check_startup_gate(unclean=unclean)
            except SystemExit:
                if not unclean or datalock.is_fully_locked():
                    clear_server_marker()
                    clear_stale_marker()
                raise
    except datalock.DatalockError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


_served = False
_idle_expired = False


def mark_served() -> None:
    """Von ``run_server``: Der Server hat wirklich Anfragen angenommen."""
    global _served
    _served = True


def finish_server(lock_on_exit: bool) -> None:
    """Nach dem Serverende: ggf. sperren, sonst nur die Marke entfernen.

    ``lock_on_exit`` greift nur, wenn der Server wirklich lief. Ein Start, der
    z. B. am fehlenden Modell scheitert, soll nicht jedes Mal sperren.
    """
    from openjarvis.security import datalock

    if _served and (lock_on_exit or _idle_expired) and datalock.is_initialised():
        if not _lock_in_process():
            return
    clear_server_marker()


def _close_databases() -> None:
    """Schließt alle SQLite-Verbindungen dieses Prozesses (der Server ist beendet).

    Offene Transaktionen verfallen dabei wie beim Prozessende.
    """
    gc.collect()
    for obj in gc.get_objects():
        if isinstance(obj, sqlite3.Connection):
            with contextlib.suppress(sqlite3.Error):
                obj.close()


@contextlib.contextmanager
def _ignore_signals():
    """Strg+C oder SIGTERM sollen nicht mitten im Sperren abbrechen."""
    old = {}
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            with contextlib.suppress(ValueError):  # nicht im Hauptthread
                sig = getattr(signal, name)
                old[sig] = signal.signal(sig, signal.SIG_IGN)
    try:
        yield
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


def _lock_in_process() -> bool:
    """Sperrt nach dem Serverende im selben Prozess. True = vollständig gesperrt."""
    from openjarvis.security import datalock

    _close_databases()
    try:
        with _ignore_signals():
            datalock.lock(before=lambda: assert_no_server(os.getpid()))
    except datalock.LockIncomplete as exc:
        _log("FEHLER", f"{exc} Ein Hilfsprozess versucht es nach dem Ende weiter.")
        print(
            "Einige Dateien sind noch belegt; sie werden nach dem Prozessende "
            "gesperrt. Kontrolle: jarvis datalock status",
            file=sys.stderr,
        )
        _spawn_lock_after_exit()
        return False
    except (datalock.DatalockError, OSError) as exc:
        _log("FEHLER", f"Sperren nicht möglich: {exc}")
        print(f"Sperren nicht möglich: {exc}", file=sys.stderr)
        return False
    _log("OK", "Tresor gesperrt.")
    print("Die Daten sind gesperrt.", file=sys.stderr)
    return True


def server_stopped(lock_on_exit: bool) -> None:
    """Nach ``jarvis stop``: Unter Windows endet der Server dabei erzwungen.

    Das ist gewollt und kein unsauberes Ende; mit ``lock_on_exit`` sperrt der
    aufrufende Befehl, was der Server selbst nicht mehr sperren konnte.
    """
    from openjarvis.security import datalock

    # Die Marke nennt den eigentlichen Server; beendet wurde evtl. nur sein Starter.
    end = time.monotonic() + 5.0
    while _marker_alive(_read_marker()) and time.monotonic() < end:
        time.sleep(0.1)
    if lock_on_exit and datalock.is_initialised():
        datalock.lock(before=assert_no_server)
    clear_stale_marker()


def _wait_and_lock(
    pid: int,
    *,
    started: float | None = None,
    deadline: float = WAIT_DEADLINE_SECONDS,
    retry_for: float = RETRY_SECONDS,
) -> bool:
    """Im abgelösten Prozess: auf Serverende warten, dann sperren. True = gesperrt.

    Regel: gesperrt wird nur, wenn der alte Server innerhalb ``deadline`` endet
    und vor JEDEM Versuch kein anderer Server (Marke oder Daemon-Eintrag)
    registriert ist. Belegte Dateien werden ``retry_for`` Sekunden lang erneut
    versucht; Erfolg gibt es nur, wenn kein Klartext mehr daliegt. Dauerhafte
    Fehler (z. B. defekter Schlüssel) werden nicht wiederholt.
    """
    from openjarvis.security import datalock

    end = time.monotonic() + deadline
    while _process_alive(pid, started):
        if time.monotonic() >= end:
            _log(
                "FEHLER",
                f"Server (PID {pid}) ist nach {deadline:.0f} s noch aktiv; "
                "Auto-Sperre abgebrochen, Daten bleiben entsperrt.",
            )
            return False
        time.sleep(0.5)
    end = time.monotonic() + retry_for
    while True:
        if datalock.is_fully_locked():
            _log("OK", "Tresor war bereits gesperrt.")
            break
        try:
            datalock.lock(before=lambda: assert_no_server(pid))
            _log("OK", "Tresor gesperrt.")
            break
        except (datalock.LockIncomplete, OSError) as exc:
            if time.monotonic() >= end:
                _log("FEHLER", f"Sperren aufgegeben: {exc}")
                return False
            time.sleep(2.0)
        except datalock.DatalockError as exc:
            _log("FEHLER", f"Sperren nicht möglich: {exc}")
            return False
    clear_server_marker(pid)
    return True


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
    pid = os.getpid()
    code = _WAIT_AND_LOCK.format(pid=pid, started=_create_time(pid))
    subprocess.Popen([sys.executable, "-c", code], **kwargs)


# Ereignisse, die nur laufende Arbeit auslöst (Kanäle, Zeitplan, Agenten, Modell).
_WORK_EVENTS = (
    "INFERENCE_START",
    "INFERENCE_END",
    "TOOL_CALL_START",
    "TOOL_CALL_END",
    "AGENT_TURN_START",
    "AGENT_TURN_END",
    "AGENT_TICK_START",
    "AGENT_TICK_END",
    "SCHEDULER_TASK_START",
    "SCHEDULER_TASK_END",
    "CHANNEL_MESSAGE_RECEIVED",
    "CHANNEL_MESSAGE_SENT",
)


def count_background_work(idle: IdleLock, bus) -> None:  # noqa: ANN001
    """Arbeit ohne HTTP-Anfrage (Kanal, Zeitplan, Agent) gilt als Aktivität."""
    from openjarvis.core.events import EventType

    for name in _WORK_EVENTS:
        bus.subscribe(EventType[name], lambda _event: idle.touch())


async def watch(
    idle: IdleLock,
    on_expired: Callable[[], None],
    *,
    interval: float | None = None,
    busy: Callable[[], bool] | None = None,
) -> None:
    """Hintergrund-Task: bei Ablauf den Server beenden; gesperrt wird danach.

    Ohne eingerichteten Tresor passiert nichts. ``busy`` meldet laufende
    Hintergrundarbeit. Läuft weiter, falls der Server trotzdem nicht endet: Nach
    einer weiteren Leerlaufzeit folgt der nächste Versuch.
    """
    global _idle_expired
    from openjarvis.security import datalock

    while True:
        await asyncio.sleep(WATCH_INTERVAL if interval is None else interval)
        if not idle.expired():
            continue
        try:
            if datalock.is_initialised() and not (busy is not None and busy()):
                logger.warning(
                    "Inaktivität: Server fährt herunter, Daten werden gesperrt."
                )
                _idle_expired = True
                on_expired()
        except Exception:
            logger.exception("Auto-Sperre konnte nicht ausgelöst werden")
        idle.touch()


__all__ = [
    "IdleLock",
    "IdleLockMiddleware",
    "assert_no_server",
    "clear_server_marker",
    "clear_stale_marker",
    "count_background_work",
    "finish_server",
    "is_background",
    "last_autolock_failure",
    "mark_served",
    "prepare_start",
    "register_server",
    "server_stopped",
    "unclean_end",
    "watch",
    "write_server_marker",
]
