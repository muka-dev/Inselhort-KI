"""Serverstart und -ende am Datentresor, Box-Profil, Befehls-Sperre, Netz-Lücken."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner

from openjarvis.security import datalock as dl
from openjarvis.security import egress, hostbind
from openjarvis.security import idle_lock as il

PASS = "korrekt pferd batterie klammer"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.delenv("OPENJARVIS_CONFIG", raising=False)
    monkeypatch.setattr(il, "_served", False, raising=False)
    monkeypatch.setattr(il, "_idle_expired", False, raising=False)
    monkeypatch.setattr("openjarvis.cli.daemon_cmd._read_pid", lambda: None)
    return tmp_path


@pytest.fixture()
def vault(home) -> Path:
    (home / "a.db").write_bytes(b"GEHEIM")
    dl.init(PASS)
    return home


def _dead_marker(home: Path) -> None:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    (home / il.MARKER_NAME).write_text(json.dumps({"pid": p.pid, "started": 1.0}))


# ---- C2/I4: Start ---------------------------------------------------------


def test_start_writes_marker_and_runs_when_clean(vault):
    il.prepare_start("127.0.0.1", 9000)
    assert (vault / il.MARKER_NAME).exists()
    assert not dl.is_locked()


def test_unclean_end_locks_and_refuses(vault, capsys):
    _dead_marker(vault)
    with pytest.raises(SystemExit) as e:
        il.prepare_start("127.0.0.1", 9000)
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "jarvis datalock unlock" in err and "nicht sauber" in err
    assert dl.is_fully_locked()
    assert not (vault / il.MARKER_NAME).exists()
    dl.unlock(PASS)
    il.prepare_start("127.0.0.1", 9000)  # keine Schleife
    assert (vault / "a.db").read_bytes() == b"GEHEIM"


def test_marker_stays_when_unclean_lock_is_incomplete(vault, monkeypatch):
    """Auch der nächste Start muss dann zuerst sperren."""
    _dead_marker(vault)

    def busy(*a):
        raise OSError("belegt")

    monkeypatch.setattr(dl, "_lock_group", busy)
    with pytest.raises(SystemExit):
        il.prepare_start("127.0.0.1", 9000)
    assert (vault / il.MARKER_NAME).exists() and not dl.is_locked()


def test_same_pid_after_container_restart_is_unclean(vault):
    import os

    (vault / il.MARKER_NAME).write_text(json.dumps({"pid": os.getpid(), "started": 1}))
    with pytest.raises(SystemExit):
        il.prepare_start("127.0.0.1", 9000)
    assert dl.is_fully_locked()


def test_foreign_host_locks_and_refuses(vault, monkeypatch, capsys):
    monkeypatch.setattr(hostbind, "host_fingerprint", lambda: "f" * 64)
    with pytest.raises(SystemExit):
        il.prepare_start("127.0.0.1", 9000)
    assert "anderer Hardware" in capsys.readouterr().err
    assert dl.is_fully_locked()


def test_second_server_is_refused(vault, capsys):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        marker = json.dumps({"pid": p.pid, "started": il._create_time(p.pid)})
        (vault / il.MARKER_NAME).write_text(marker)
        with pytest.raises(SystemExit):
            il.prepare_start("127.0.0.1", 9000)
        assert "läuft bereits" in capsys.readouterr().err
        assert (vault / il.MARKER_NAME).read_text() == marker
        assert not dl.is_locked()
    finally:
        p.kill()
        p.wait()


def test_refused_start_removes_marker(vault):
    dl.lock()
    with pytest.raises(SystemExit):
        il.prepare_start("127.0.0.1", 9000)
    assert not (vault / il.MARKER_NAME).exists()


# ---- C2/I5: Ende ----------------------------------------------------------


@pytest.mark.parametrize(
    ("served", "on_exit", "idle", "locked"),
    [
        (True, True, False, True),
        (True, False, True, True),
        (True, False, False, False),
        (False, True, False, False),  # Start gescheitert
    ],
)
def test_finish_locks_only_when_wanted(
    vault, monkeypatch, served, on_exit, idle, locked
):
    monkeypatch.setattr(il, "_served", served)
    monkeypatch.setattr(il, "_idle_expired", idle)
    il.register_server("127.0.0.1", 9000)
    il.finish_server(on_exit)
    assert dl.is_fully_locked() is locked
    assert not (vault / il.MARKER_NAME).exists()


@pytest.mark.parametrize("on_exit", [True, False])
def test_stop_is_not_an_unclean_end(vault, on_exit):
    """Unter Windows endet der Server bei ``stop`` erzwungen und lässt die Marke da."""
    _dead_marker(vault)
    il.server_stopped(on_exit)
    assert not (vault / il.MARKER_NAME).exists()
    assert dl.is_fully_locked() is on_exit


def test_finish_closes_own_databases_first(vault, monkeypatch):
    monkeypatch.setattr(il, "_served", True)
    con = sqlite3.connect(vault / "offen.db")
    con.execute("create table t(x)")
    con.commit()
    il.register_server("127.0.0.1", 9000)
    il.finish_server(True)
    assert dl.is_fully_locked()
    with pytest.raises(sqlite3.ProgrammingError):
        con.execute("select 1")


def test_finish_with_busy_file_keeps_marker_and_uses_helper(vault, monkeypatch):
    monkeypatch.setattr(il, "_served", True)
    spawned = []
    monkeypatch.setattr(il, "_spawn_lock_after_exit", lambda: spawned.append(1))

    def busy(*a):
        raise OSError("belegt")

    monkeypatch.setattr(dl, "_lock_group", busy)
    il.register_server("127.0.0.1", 9000)
    il.finish_server(True)
    assert spawned == [1]
    assert (vault / il.MARKER_NAME).exists()
    assert "NICHT vollständig" in il.last_autolock_failure()


def test_helper_never_reports_success_with_plaintext_left(vault, monkeypatch):
    def busy(*a):
        raise OSError("belegt")

    monkeypatch.setattr(dl, "_lock_group", busy)
    monkeypatch.setattr(il, "_process_alive", lambda pid, started: False)
    monkeypatch.setattr(il.time, "sleep", lambda s: None)
    assert il._wait_and_lock(123, retry_for=0) is False
    assert "a.db" in il.last_autolock_failure()


# ---- C3: Verdrahtung in der App -------------------------------------------


def _app(tmp_path, monkeypatch, *, manager=None, bus=None):
    from types import SimpleNamespace

    from openjarvis.core.config import LoginConfig
    from openjarvis.server.app import create_app

    monkeypatch.setattr(il, "WATCH_INTERVAL", 0.01)
    sec = SimpleNamespace(login=LoginConfig(), idle_lock_minutes=1)
    app = create_app(
        MagicMock(),
        "m",
        config=SimpleNamespace(security=sec),
        agent_manager=manager,
        bus=bus,
    )
    stops: list[int] = []
    app.state.idle_shutdown = lambda: stops.append(1)
    return app, stops


def _start_idle(app) -> None:
    """Nur den Leerlauf-Task der App starten und kurz laufen lassen."""

    async def run():
        for handler in app.router.on_startup:
            if handler.__name__ == "_start_idle_watch":
                await handler()
        app.state.idle_lock._last = -1e9
        await asyncio.sleep(0.1)
        app.state.idle_task.cancel()

    asyncio.run(run())


def test_app_idle_watch_is_wired(home, monkeypatch):
    app, stops = _app(home, monkeypatch)
    _start_idle(app)
    assert stops == []  # kein Tresor: Server läuft weiter
    (home / "a.db").write_bytes(b"GEHEIM")
    dl.init(PASS)
    _start_idle(app)
    assert stops == [1]


def test_app_running_agent_blocks_idle_shutdown(vault, monkeypatch):
    manager = MagicMock()
    manager.list_agents.return_value = [{"status": "running"}]
    app, stops = _app(vault, monkeypatch, manager=manager)
    _start_idle(app)
    assert stops == []


def test_app_background_events_count_as_activity(vault, monkeypatch):
    from openjarvis.core.events import EventBus, EventType

    bus = EventBus()
    app, _ = _app(vault, monkeypatch, bus=bus)
    idle = app.state.idle_lock
    idle._last = -1e9
    assert idle.expired()
    bus.publish(EventType.CHANNEL_MESSAGE_RECEIVED, {})
    assert not idle.expired()


def test_background_requests_do_not_touch_idle(home, monkeypatch):
    from starlette.testclient import TestClient

    app, _ = _app(home, monkeypatch)
    client = TestClient(app)
    idle = app.state.idle_lock
    for path, headers in (
        ("/x", {"X-OpenJarvis-Background": "1"}),
        ("/auth/status", {}),
        ("/v1/savings", {}),
    ):
        idle._last = -1e9
        client.get(path, headers=headers)
        assert idle.expired(), path
    client.get("/x")
    assert not idle.expired()


# ---- I1: Box-Profil -------------------------------------------------------


def test_box_profile_enables_every_layer():
    from openjarvis.core.config import SecurityConfig, load_config

    sec = load_config(
        ROOT / "configs" / "openjarvis" / "examples" / "autarkie-box.toml"
    ).security
    assert sec.block_egress is True
    assert sec.require_disk_encryption is True
    assert sec.allow_unknown_disk_encryption is False
    assert sec.idle_lock_minutes == 30
    assert sec.lock_on_exit is True
    assert sec.login.enabled is True
    assert SecurityConfig().lock_on_exit is False


# ---- I7: Befehls-Sperre ---------------------------------------------------


def test_cli_commands_with_user_data_are_refused_while_locked(vault):
    from openjarvis.cli import cli

    dl.lock()
    before = {p.name for p in vault.iterdir()}
    for args in (["ask", "hallo"], ["memory", "stats"], ["vault", "list"], []):
        r = CliRunner().invoke(cli, args)
        assert r.exit_code != 0, args
        assert "jarvis datalock unlock" in r.output, args
    assert {p.name for p in vault.iterdir()} == before
    r = CliRunner().invoke(cli, ["datalock", "status"])
    assert r.exit_code == 0 and "GESPERRT" in r.output


def test_every_exempt_command_exists():
    from openjarvis.cli import _LOCKED_OK, cli

    assert _LOCKED_OK <= set(cli.commands)


def test_verbose_log_is_not_created_while_locked(vault):
    from openjarvis.cli import cli

    dl.lock()
    CliRunner().invoke(cli, ["--verbose", "datalock", "status"])
    assert not (vault / "cli.log").exists()


# ---- I6: Netz-Lücken ------------------------------------------------------


def _block(home: Path) -> None:
    (home / "config.toml").write_text("[security]\nblock_egress = true\n")


def test_http_request_skips_rust_client_with_guard(home, monkeypatch):
    from openjarvis.tools.http_request import HttpRequestTool

    rust = MagicMock()
    monkeypatch.setattr("openjarvis._rust_bridge.get_rust_module", lambda: rust)
    monkeypatch.setattr(
        "openjarvis.tools.http_request.check_ssrf", lambda url: None, raising=False
    )
    egress.install_guard()
    try:
        r = HttpRequestTool().execute(url="http://192.0.2.1/", timeout=2)
    finally:
        egress.uninstall_guard()
    assert not r.success
    rust.HttpRequestTool.assert_not_called()


@pytest.mark.parametrize(
    ("model", "host"),
    [
        ("mistral", "registry.ollama.ai"),
        ("ns/modell:7b", "registry.ollama.ai"),
        ("hf.co/ns/modell", "hf.co"),
        ("https://reg.example:5000/ns/m", "reg.example"),
    ],
)
def test_model_pull_needs_allowance(home, monkeypatch, model, host):
    assert egress.model_pull_refusal(model) is None  # Wächter aus
    _block(home)
    assert f"jarvis egress allow {host}" in egress.model_pull_refusal(model)
    monkeypatch.setattr(egress, "host_allowed", lambda h: h == host)
    assert egress.model_pull_refusal(model) is None


def test_cli_pull_is_refused_without_contacting_ollama(home, monkeypatch):
    import importlib

    from rich.console import Console

    model = importlib.import_module("openjarvis.cli.model")
    _block(home)
    monkeypatch.setattr(
        "httpx.stream", lambda *a, **k: pytest.fail("Ollama wurde angesprochen")
    )
    assert model.ollama_pull("http://127.0.0.1:1", "mistral", Console()) is False
