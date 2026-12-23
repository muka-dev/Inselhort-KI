"""Teilsperre, Abbruch zwischen den Schritten, Unterordner und Prozess-Sperre."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from click.testing import CliRunner

from openjarvis.cli.datalock_cmd import datalock as cli
from openjarvis.security import datalock as dl

PASS = "korrekt pferd batterie klammer"
DATA = {
    "a.db": b"AAAA" * 500,
    "a.db-wal": b"WAL" * 90,
    "blobs/attachments.db": b"BLOB" * 40,
    "MEMORY.md": "Mein Gedächtnis".encode(),
    "memory_facts.jsonl": b'{"fakt": 1}\n',
    "credentials.toml": b"token='x'",
    "connectors/gmail.json": b'{"refresh": "r"}',
    "learning/pending_review/s1.json": b"{}",
}
OUTSIDE = {
    "config.toml": b"[server]\n",
    "accounts.json": b"{}",
    "totp-anna.json": b"{}",
    "restricted-tools-2fa.json": b"{}",
    "egress.json": b"{}",
    "hostbind.log": b"x",
    "notizen.txt": b"egal",
    "skills/s/SKILL.md": b"egal",
    "src/tests/fixture.db": b"Programmordner",
}


def _write(d: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(data)


def _snap(d: Path) -> dict[str, bytes]:
    return {
        p.relative_to(d).as_posix(): p.read_bytes()
        for p in d.rglob("*")
        if p.is_file() and not p.name.startswith("datalock-")
    }


@pytest.fixture()
def box(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.delenv("OPENJARVIS_CONFIG", raising=False)
    _write(tmp_path, DATA)
    dl.init(PASS)
    return tmp_path


# ---- I2: Umfang -----------------------------------------------------------


def test_covers_subfolders_and_sensitive_files_only(box):
    _write(box, OUTSIDE)
    assert dl.lock() == len(DATA)
    snap = _snap(box)
    assert set(snap) == {f"{n}.enc" for n in DATA} | set(OUTSIDE)
    assert {n: snap[n] for n in OUTSIDE} == OUTSIDE
    assert dl.unlock(PASS) == len(DATA)
    assert _snap(box) == DATA | OUTSIDE


def test_subfolder_path_is_bound(box):
    """Eine .enc lässt sich nicht unbemerkt an eine andere Stelle legen."""
    dl.lock()
    (box / "blobs" / "attachments.db.enc").replace(box / "attachments.db.enc")
    with pytest.raises(dl.DatalockError):
        dl.unlock(PASS)
    assert dl.is_locked()


def test_foreign_enc_in_whole_folder_is_left_alone(box):
    _write(box, {"connectors/fremd.json.enc": b"nicht von uns"})
    dl.lock()
    dl.unlock(PASS)
    assert _snap(box)["connectors/fremd.json.enc"] == b"nicht von uns"


def test_links_are_not_followed_but_reported(box, tmp_path_factory):
    outside = tmp_path_factory.mktemp("fremd")
    (outside / "x.db").write_bytes(b"FREMD")
    link = box / "logs"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            check=True,
            capture_output=True,
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    dl.lock()
    assert (outside / "x.db").read_bytes() == b"FREMD"
    assert dl.linked_targets() == ["logs"]
    assert "logs" in CliRunner().invoke(cli, ["status"]).output


# ---- C1: Teilsperre -------------------------------------------------------


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS: keine Belegt-Prüfung")
def test_busy_database_is_reported_and_completable(box):
    con = sqlite3.connect(box / "busy.db")
    con.execute("create table t(x)")
    con.execute("insert into t values('GEHEIM')")
    con.commit()
    busy = (box / "busy.db").read_bytes()
    with pytest.raises(dl.LockIncomplete) as e:
        dl.lock()
    assert list(e.value.remaining) == ["busy.db"]
    assert e.value.count == len(DATA)  # alles andere ist gesperrt
    assert dl.is_locked() and not dl.is_fully_locked()
    r = CliRunner().invoke(cli, ["status"])
    assert "TEILWEISE GESPERRT" in r.output and "busy.db" in r.output
    r = CliRunner().invoke(cli, ["lock"])
    assert r.exit_code != 0 and "busy.db" in r.output
    con.close()
    assert dl.lock() == 1
    assert dl.is_fully_locked()
    dl.unlock(PASS)
    assert _snap(box) == DATA | {"busy.db": busy}


def test_unlock_works_from_partial_lock(box):
    dl.lock()
    _write(box, {"neu.db": b"NEU"})
    assert not dl.is_fully_locked()
    dl.unlock(PASS)
    assert _snap(box) == DATA | {"neu.db": b"NEU"}


def test_unlock_conflict_names_way_out_and_it_works(box):
    dl.lock()
    _write(box, {"a.db": b"NEU ANGELEGT"})
    before = _snap(box)
    with pytest.raises(dl.DatalockError, match="datalock lock"):
        dl.unlock(PASS)
    assert _snap(box) == before
    dl.lock()
    r = CliRunner().invoke(cli, ["unlock"], input=PASS + "\n")
    assert r.exit_code == 0 and ".konflikt-" in r.output
    snap = _snap(box)
    assert {n: snap[n] for n in DATA} == DATA
    extra = [v for n, v in snap.items() if n not in DATA]
    assert extra == [b"NEU ANGELEGT"]


def test_new_database_never_mixes_with_old_wal(box):
    """Alte .enc + neue Datenbank mit neuem WAL: zusammen in die Konfliktkopie."""
    dl.lock()
    _write(box, {"a.db": b"NEU", "a.db-wal": b"NEUWAL", "a.db-shm": b"NEUSHM"})
    dl.lock()
    dl.unlock(PASS)
    snap = _snap(box)
    assert snap["a.db"] == DATA["a.db"] and snap["a.db-wal"] == DATA["a.db-wal"]
    assert "a.db-shm" not in snap
    stems = {n.split(".db")[0] for n in snap if ".konflikt-" in n}
    assert len(stems) == 1


# ---- Abbruch an jeder Stelle ----------------------------------------------


class Crash(BaseException):
    """Wie kill -9: kein ``except OSError`` darf dazwischenkommen."""


def _crash_at(monkeypatch, n: int) -> list[int]:
    """Lässt die n-te verändernde Dateioperation abbrechen (vorher)."""
    calls = [0]

    def wrap(real):
        def op(*a, **k):
            calls[0] += 1
            if calls[0] >= n:
                raise Crash
            return real(*a, **k)

        return op

    for owner, name in (
        (os, "replace"),
        (Path, "replace"),
        (Path, "unlink"),
        (dl, "_write_sync"),
    ):
        monkeypatch.setattr(owner, name, wrap(getattr(owner, name)))
    return calls


@pytest.mark.parametrize("step", ["lock", "unlock"])
@pytest.mark.parametrize("then", ["lock", "unlock"])
def test_crash_between_any_two_steps_loses_nothing(tmp_path, monkeypatch, step, then):
    files = {"a.db": b"A" * 99, "a.db-wal": b"W" * 9, "connectors/g.json": b"{}"}
    n = 0
    while True:
        n += 1
        assert n < 100
        d = tmp_path / f"{n}"
        _write(d, files)
        dl.init(PASS, data_dir=d)
        if step == "unlock":
            dl.lock(data_dir=d)
        with monkeypatch.context() as m:
            _crash_at(m, n)
            try:
                if step == "lock":
                    dl.lock(data_dir=d)
                else:
                    dl.unlock(PASS, data_dir=d)
                crashed = False
            except Crash:
                crashed = True
        if then == "lock":
            dl.lock(data_dir=d)
            assert dl.is_fully_locked(d)
            assert not [p for p in _snap(d) if not p.endswith(".enc")]
        dl.unlock(PASS, data_dir=d)
        assert _snap(d) == files, f"Abbruch vor Schritt {n}"
        if not crashed:
            break
    assert n > 6


# ---- I4: Prozess-Sperre ---------------------------------------------------


def test_concurrent_lock_and_unlock_keep_every_byte(box):
    errors: list[BaseException] = []

    def work(fn) -> None:
        for _ in range(3):
            try:
                fn()
            except dl.DatalockError:
                pass
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

    ts = [
        threading.Thread(target=work, args=(f,))
        for f in (dl.lock, dl.lock, lambda: dl.unlock(PASS), lambda: dl.unlock(PASS))
    ]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errors == []
    if dl.is_locked():
        dl.unlock(PASS)
    assert _snap(box) == DATA


def test_lock_cmd_refuses_while_server_runs(box):
    from openjarvis.security import idle_lock as il

    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        (box / il.MARKER_NAME).write_text(
            f'{{"pid": {p.pid}, "started": {il._create_time(p.pid)}}}'
        )
        r = CliRunner().invoke(cli, ["lock"])
        assert r.exit_code != 0 and "Server" in r.output
        assert not dl.is_locked()
    finally:
        p.kill()
        p.wait()
    assert CliRunner().invoke(cli, ["lock"]).exit_code == 0
    assert not (box / il.MARKER_NAME).exists()
