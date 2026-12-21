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
    asyncio.run(il.watch(idle, lambda: stopped.append(1), interval=0.01))
    assert spawned == [1] and stopped == [1]


def test_wait_and_lock_locks_after_process_gone(home):
    import subprocess
    import sys

    from openjarvis.security import idle_lock as il

    (home / "a.db").write_bytes(b"GEHEIM")
    dl.init("passphrase eins", data_dir=home)
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    il._wait_and_lock(p.pid)
    assert dl.is_locked(home)
