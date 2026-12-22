"""Startsperre im gesperrten Zustand und Auto-Sperre bei Inaktivität."""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from openjarvis.security import datalock as dl
from openjarvis.security.idle_lock import IdleLock, IdleLockMiddleware


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    return tmp_path


def test_serve_refuses_when_locked(home):
    (home / "a.db").write_bytes(b"x")
    dl.init("passphrase eins", data_dir=home)
    dl.lock(data_dir=home)
    with pytest.raises(SystemExit) as exc:
        dl.check_startup_gate()
    assert exc.value.code == 1


def test_gate_message_names_unlock(home, capsys):
    (home / "a.db").write_bytes(b"x")
    dl.init("passphrase eins", data_dir=home)
    dl.lock(data_dir=home)
    with pytest.raises(SystemExit):
        dl.check_startup_gate()
    assert "jarvis datalock unlock" in capsys.readouterr().err


def test_serve_starts_when_unlocked_or_not_initialized(home):
    dl.check_startup_gate()  # nie initialisiert
    (home / "a.db").write_bytes(b"x")
    dl.init("passphrase eins", data_dir=home)
    dl.check_startup_gate()  # initialisiert, entsperrt


def test_idle_lock_expires_after_timeout():
    idle = IdleLock(60, clock=lambda: 1000.0)
    idle.touch()
    assert idle.expired(now=1059.0) is False
    assert idle.expired(now=1060.0) is True


def test_idle_lock_touch_resets():
    t = [0.0]
    idle = IdleLock(10, clock=lambda: t[0])
    t[0] = 9.0
    idle.touch()
    assert idle.expired(now=18.0) is False
    assert idle.expired(now=19.0) is True


def test_idle_lock_disabled_never_expires():
    assert IdleLock(0).expired(now=1e12) is False


def test_middleware_touches_except_health():
    async def ok(request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/health", ok), Route("/x", ok)])
    t = [0.0]
    idle = IdleLock(10, clock=lambda: t[0])
    app.add_middleware(IdleLockMiddleware, idle=idle)
    c = TestClient(app)
    t[0] = 8.0
    c.get("/health")
    assert idle.expired(now=10.0) is True  # Health hält nicht wach
    c.get("/x")
    assert idle.expired(now=10.0) is False


def test_security_config_default_and_toml(home):
    from openjarvis.core.config import SecurityConfig, load_config

    assert SecurityConfig().idle_lock_minutes == 30
    p = home / "config.toml"
    p.write_text("[security]\nidle_lock_minutes = 5\n", encoding="utf-8")
    assert load_config(p).security.idle_lock_minutes == 5


def test_lock_if_initialised_only(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    calls = []
    monkeypatch.setattr(il, "_spawn_lock_after_exit", lambda: calls.append(1))
    assert il.schedule_lock_on_exit() is False  # kein Tresor
    (home / "a.db").write_bytes(b"x")
    dl.init("passphrase eins", data_dir=home)
    assert il.schedule_lock_on_exit() is True
    assert calls == [1]


def test_watch_schedules_lock_and_shuts_down(home, monkeypatch):
    import asyncio

    from openjarvis.security import idle_lock as il

    (home / "a.db").write_bytes(b"x")
    dl.init("passphrase eins", data_dir=home)
    spawned, stopped = [], []
    monkeypatch.setattr(il, "_spawn_lock_after_exit", lambda: spawned.append(1))
    idle = IdleLock(1, clock=lambda: 100.0)
    idle._last = 0.0
    async def run():
        try:
            await asyncio.wait_for(
                il.watch(idle, lambda: stopped.append(1), interval=0.01), 0.05
            )
        except asyncio.TimeoutError:
            pass

    asyncio.run(run())
    assert spawned[:1] == [1] and stopped[:1] == [1]


def test_wait_and_lock_locks_after_process_gone(home, monkeypatch):
    import subprocess
    import sys

    from openjarvis.security import idle_lock as il

    (home / "a.db").write_bytes(b"GEHEIM")
    dl.init("passphrase eins", data_dir=home)
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    monkeypatch.setattr(il, "_server_running", lambda *a, **k: False)
    il._wait_and_lock(p.pid)
    assert dl.is_locked(home)


# ---- Fix-Runde 1 ----------------------------------------------------------


def _vault(home):
    (home / "a.db").write_bytes(b"GEHEIM")
    dl.init("passphrase eins", data_dir=home)


def test_is_initialised(home):
    assert dl.is_initialised() is False
    _vault(home)
    assert dl.is_initialised() is True


def test_wait_deadline_aborts_without_lock(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    _vault(home)
    monkeypatch.setattr(il, "_process_alive", lambda pid, started: True)
    monkeypatch.setattr(il.time, "sleep", lambda s: None)
    t = iter(range(0, 10000, 100))
    monkeypatch.setattr(il.time, "monotonic", lambda: next(t))
    assert il._wait_and_lock(123, deadline=300) is False
    assert not dl.is_locked(home)
    assert "noch aktiv" in il.last_autolock_failure()


def test_lock_aborted_when_new_server_appears(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    _vault(home)
    monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
    monkeypatch.setattr(il, "_server_running", lambda *a, **k: True)
    assert il._wait_and_lock(123) is False
    assert not dl.is_locked(home)
    assert "Server" in il.last_autolock_failure()


def test_already_locked_no_second_lock(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    _vault(home)
    dl.lock(data_dir=home)
    calls = []
    monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
    monkeypatch.setattr(il, "_server_running", lambda *a, **k: False)
    monkeypatch.setattr(dl, "lock", lambda **k: calls.append(1))
    assert il._wait_and_lock(123) is True
    assert calls == []


def test_permanent_datalock_error_single_attempt_and_log(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    _vault(home)
    calls = []

    def boom(**k):
        calls.append(1)
        raise dl.DatalockError("Schlüsseldatei beschädigt")

    monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
    monkeypatch.setattr(il, "_server_running", lambda *a, **k: False)
    monkeypatch.setattr(dl, "lock", boom)
    monkeypatch.setattr(il.time, "sleep", lambda s: None)
    assert il._wait_and_lock(123) is False
    assert calls == [1]
    assert "beschädigt" in il.last_autolock_failure()
    assert (home / "datalock-autolock.log").exists()


def test_oserror_is_retried_then_success_clears_failure(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    _vault(home)
    real = dl.lock
    n = [0]

    def flaky(**k):
        n[0] += 1
        if n[0] < 3:
            raise PermissionError("belegt")
        return real(**k)

    monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
    monkeypatch.setattr(il, "_server_running", lambda *a, **k: False)
    monkeypatch.setattr(dl, "lock", flaky)
    monkeypatch.setattr(il.time, "sleep", lambda s: None)
    assert il._wait_and_lock(123) is True
    assert n[0] == 3 and dl.is_locked(home)
    assert il.last_autolock_failure() is None


def test_watch_rearms_after_shutdown_did_not_happen(home, monkeypatch):
    import asyncio

    from openjarvis.security import idle_lock as il

    _vault(home)
    monkeypatch.setattr(il, "_spawn_lock_after_exit", lambda: None)
    t = [0.0]

    def clock():
        t[0] += 6.0  # Zeit vergeht bei jedem Blick
        return t[0]

    idle = IdleLock(10, clock=clock)
    stops = []

    def stop():
        stops.append(1)  # Server läuft trotzdem weiter

    async def run():
        task = asyncio.create_task(il.watch(idle, stop, interval=0.01))
        await asyncio.sleep(0.1)
        done = task.done()
        task.cancel()
        return done

    assert asyncio.run(run()) is False  # watch läuft weiter
    assert len(stops) >= 2


def test_inflight_blocks_expiry():
    t = [0.0]
    idle = IdleLock(10, clock=lambda: t[0])
    idle.begin()
    t[0] = 1000.0
    assert idle.expired() is False
    idle.end()
    assert idle.expired(now=1000.0) is False  # end() zählt als Aktivität
    assert idle.expired(now=1010.0) is True


def test_streaming_request_counts_as_inflight():
    from starlette.responses import StreamingResponse

    t = [0.0]
    idle = IdleLock(10, clock=lambda: t[0])
    seen = []

    async def gen():
        t[0] = 500.0
        seen.append(idle.expired())
        yield b"a"

    async def stream(request):
        return StreamingResponse(gen())

    app = Starlette(routes=[Route("/s", stream)])
    app.add_middleware(IdleLockMiddleware, idle=idle)
    TestClient(app).get("/s")
    assert seen == [False]
    assert idle.inflight == 0


def test_inflight_decrements_on_exception():
    async def bad(request):
        raise RuntimeError("kaputt")

    app = Starlette(routes=[Route("/b", bad)])
    idle = IdleLock(10)
    app.add_middleware(IdleLockMiddleware, idle=idle)
    with pytest.raises(RuntimeError):
        TestClient(app).get("/b")
    assert idle.inflight == 0


def test_websocket_counts_until_close():
    from starlette.routing import WebSocketRoute

    idle = IdleLock(10)
    during = []

    async def ws(websocket):
        await websocket.accept()
        during.append(idle.inflight)
        await websocket.close()

    app = Starlette(routes=[WebSocketRoute("/v1/chat/stream", ws)])
    app.add_middleware(IdleLockMiddleware, idle=idle)
    with TestClient(app).websocket_connect("/v1/chat/stream"):
        pass
    assert during == [1]
    assert idle.inflight == 0


# ---- Fix-Runde 2 ----------------------------------------------------------


def _listener():
    import socket

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    return srv, srv.getsockname()[1]


def test_unrelated_listener_on_configured_port_does_not_abort_lock(home, monkeypatch):
    """Ein fremdes Programm auf dem Konfig-Port darf das Sperren nicht verhindern."""
    from types import SimpleNamespace

    from openjarvis.security import idle_lock as il

    _vault(home)
    srv, port = _listener()
    try:
        cfg = SimpleNamespace(server=SimpleNamespace(host="127.0.0.1", port=port))
        monkeypatch.setattr("openjarvis.core.config.load_config", lambda *a, **k: cfg)
        monkeypatch.setattr("openjarvis.cli.daemon_cmd._read_pid", lambda: None)
        monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
        assert il._wait_and_lock(123) is True
        assert dl.is_locked(home)
    finally:
        srv.close()


def test_unrelated_listener_on_old_server_port_does_not_abort_lock(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    _vault(home)
    srv, port = _listener()
    try:
        monkeypatch.setattr("openjarvis.cli.daemon_cmd._read_pid", lambda: None)
        monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
        assert il._wait_and_lock(123, host="127.0.0.1", port=port) is True
        assert dl.is_locked(home)
    finally:
        srv.close()


def test_reused_pid_with_other_start_time_is_stale(home):
    import json
    import os

    from openjarvis.security import idle_lock as il

    (home / il.MARKER_NAME).write_text(
        json.dumps({"pid": os.getpid(), "started": 1.0, "host": "h", "port": 1})
    )
    assert il._server_running(123) is False


def test_live_marker_with_matching_start_time_aborts(home):
    import json
    import os

    from openjarvis.security import idle_lock as il

    (home / il.MARKER_NAME).write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "started": il._create_time(os.getpid()),
                "host": "h",
                "port": 1,
            }
        )
    )
    assert il._server_running(123) is True


def test_marker_write_failure_returns_false(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    monkeypatch.setattr(il.os, "replace", _raise_oserror)
    assert il.write_server_marker("127.0.0.1", 9000) is False


def _raise_oserror(*a, **k):
    raise OSError("schreibgeschützt")


def test_register_server_refuses_when_marker_fails_and_vault_initialised(
    home, monkeypatch, capsys
):
    from openjarvis.security import idle_lock as il

    _vault(home)
    monkeypatch.setattr(il.os, "replace", _raise_oserror)
    with pytest.raises(SystemExit):
        il.register_server("127.0.0.1", 9000)
    assert "server-running.json" in capsys.readouterr().err


def test_register_server_tolerates_marker_failure_without_vault(home, monkeypatch):
    from openjarvis.security import idle_lock as il

    monkeypatch.setattr(il.os, "replace", _raise_oserror)
    il.register_server("127.0.0.1", 9000)


def test_marker_of_live_foreign_server_aborts(home, monkeypatch):
    import json

    from openjarvis.security import idle_lock as il

    _vault(home)
    (home / il.MARKER_NAME).write_text(
        json.dumps({"pid": 999, "started": None, "host": "h", "port": 1})
    )
    alive = lambda pid, started: pid == 999  # noqa: E731
    monkeypatch.setattr(il, "_process_alive", alive)
    assert il._server_running(123) is True


def test_stale_marker_does_not_block_lock(home, monkeypatch):
    import json

    from openjarvis.security import idle_lock as il

    _vault(home)
    (home / il.MARKER_NAME).write_text(
        json.dumps({"pid": 999, "started": None, "host": "h", "port": 1})
    )
    monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
    monkeypatch.setattr("openjarvis.cli.daemon_cmd._read_pid", lambda: None)
    assert il._wait_and_lock(123) is True
    assert dl.is_locked(home)


def test_marker_roundtrip_and_own_clear(home):
    import json
    import os

    from openjarvis.security import idle_lock as il

    il.write_server_marker("127.0.0.1", 9000)
    m = json.loads((home / il.MARKER_NAME).read_text())
    assert m["pid"] == os.getpid() and m["port"] == 9000
    il.clear_server_marker()
    assert not (home / il.MARKER_NAME).exists()


def test_passive_ws_does_not_block_expiry():
    from starlette.routing import WebSocketRoute

    idle = IdleLock(10)
    during = []

    async def ws(websocket):
        await websocket.accept()
        during.append(idle.inflight)
        await websocket.close()

    app = Starlette(routes=[WebSocketRoute("/v1/agents/events", ws)])
    app.add_middleware(IdleLockMiddleware, idle=idle)
    with TestClient(app).websocket_connect("/v1/agents/events"):
        pass
    assert during == [0]


def test_chat_ws_still_blocks_expiry():
    from starlette.routing import WebSocketRoute

    idle = IdleLock(10)
    during = []

    async def ws(websocket):
        await websocket.accept()
        during.append(idle.inflight)
        await websocket.close()

    app = Starlette(routes=[WebSocketRoute("/v1/chat/stream", ws)])
    app.add_middleware(IdleLockMiddleware, idle=idle)
    with TestClient(app).websocket_connect("/v1/chat/stream"):
        pass
    assert during == [1]
