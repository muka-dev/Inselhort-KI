"""Tests für den Datentresor (Ebene 2)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from openjarvis.security import datalock as dl

PASS = "korrekt pferd batterie klammer ü"


@pytest.fixture()
def box(tmp_path: Path) -> Path:
    (tmp_path / "a.db").write_bytes(b"GEHEIM-A" * 100)
    (tmp_path / "a.db-wal").write_bytes(b"WAL-INHALT" * 10)
    (tmp_path / "a.db-shm").write_bytes(b"SHM" * 10)
    (tmp_path / "b.db").write_bytes(b"GEHEIM-B")
    (tmp_path / "notizen.txt").write_text("bleibt")
    dl.init(PASS, data_dir=tmp_path)
    return tmp_path


def _enc(d: Path) -> list[str]:
    return sorted(p.name for p in d.glob("*.enc"))


def test_lock_needs_no_passphrase(box: Path) -> None:
    assert dl.lock(data_dir=box) == 4
    assert dl.is_locked(box)


def test_lock_covers_wal_and_shm_sidecars(box: Path) -> None:
    dl.lock(data_dir=box)
    assert _enc(box) == ["a.db-shm.enc", "a.db-wal.enc", "a.db.enc", "b.db.enc"]
    assert not list(box.glob("*.db*")) or all(
        p.suffix == ".enc" for p in box.glob("*.db*")
    )
    assert (box / "notizen.txt").exists()


def test_lock_replaces_plaintext_with_enc(box: Path) -> None:
    dl.lock(data_dir=box)
    assert not (box / "a.db").exists()
    raw = (box / "a.db.enc").read_bytes()
    assert raw.startswith(b"OJLK1")
    assert b"GEHEIM-A" not in raw


def test_unlock_restores_exact_bytes(box: Path) -> None:
    before = {p.name: p.read_bytes() for p in box.glob("*.db*")}
    dl.lock(data_dir=box)
    assert dl.unlock(PASS, data_dir=box) == 4
    assert not dl.is_locked(box)
    assert {p.name: p.read_bytes() for p in box.glob("*.db*")} == before
    assert _enc(box) == []


def test_wrong_passphrase_raises_and_changes_nothing(box: Path) -> None:
    dl.lock(data_dir=box)
    snap = {p.name: p.read_bytes() for p in box.iterdir()}
    with pytest.raises(dl.DatalockError):
        dl.unlock("falsch", data_dir=box)
    assert {p.name: p.read_bytes() for p in box.iterdir()} == snap


def test_lock_is_idempotent(box: Path) -> None:
    dl.lock(data_dir=box)
    snap = {p.name: p.read_bytes() for p in box.glob("*.enc")}
    assert dl.lock(data_dir=box) == 0
    assert {p.name: p.read_bytes() for p in box.glob("*.enc")} == snap


def test_interrupted_lock_can_resume(box: Path, monkeypatch) -> None:
    real = dl._encrypt_file
    calls = {"n": 0}

    def boom(*a, **k):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt
        return real(*a, **k)

    monkeypatch.setattr(dl, "_encrypt_file", boom)
    with pytest.raises(KeyboardInterrupt):
        dl.lock(data_dir=box)
    monkeypatch.setattr(dl, "_encrypt_file", real)
    assert dl.lock(data_dir=box) >= 1
    assert len(_enc(box)) == 4
    dl.unlock(PASS, data_dir=box)
    assert (box / "b.db").read_bytes() == b"GEHEIM-B"
    assert (box / "a.db").read_bytes() == b"GEHEIM-A" * 100


def test_new_plaintext_next_to_enc_is_kept_as_konflikt_copy_old_data_recoverable(
    box: Path,
) -> None:
    dl.lock(data_dir=box)
    (box / "b.db").write_bytes(b"")  # z. B. leere DB nach erstem connect()
    dl.lock(data_dir=box)
    assert not (box / "b.db").exists()
    dl.unlock(PASS, data_dir=box)
    assert (box / "b.db").read_bytes() == b"GEHEIM-B"
    konflikt = [p for p in box.glob("b.konflikt-*.db")]
    assert len(konflikt) == 1 and konflikt[0].read_bytes() == b""


def test_leftover_unlock_tmp_plaintext_is_shredded_by_lock(box: Path) -> None:
    dl.lock(data_dir=box)
    for n in ("a.db.tmp", "a.db-wal.tmp", "a.db-shm.tmp"):
        (box / n).write_bytes(b"KLARTEXT")
    (box / "notizen.txt.tmp").write_bytes(b"bleibt")
    dl.lock(data_dir=box)
    assert not list(box.glob("a.db*.tmp"))
    assert (box / "notizen.txt.tmp").exists()


def test_unlock_replaces_leftover_tmp(box: Path) -> None:
    dl.lock(data_dir=box)
    (box / "a.db.tmp").write_bytes(b"MUELL")
    dl.unlock(PASS, data_dir=box)
    assert not (box / "a.db.tmp").exists()
    assert (box / "a.db").read_bytes() == b"GEHEIM-A" * 100


def test_flipped_bit_in_public_key_aborts_lock(box: Path) -> None:
    import base64, json

    kp = box / dl.KEY_FILE
    k = json.loads(kp.read_text())
    raw = bytearray(base64.b64decode(k["public"]))
    raw[0] ^= 1
    k["public"] = base64.b64encode(bytes(raw)).decode()
    kp.write_text(json.dumps(k))
    with pytest.raises(dl.DatalockError):
        dl.lock(data_dir=box)
    assert (box / "a.db").exists() and _enc(box) == []


def test_wrong_length_public_key_aborts_lock(box: Path) -> None:
    import base64, json

    kp = box / dl.KEY_FILE
    k = json.loads(kp.read_text())
    k["public"] = base64.b64encode(b"kurz").decode()
    kp.write_text(json.dumps(k))
    with pytest.raises(dl.DatalockError):
        dl.lock(data_dir=box)
    assert (box / "a.db").exists()


def test_leftover_tmp_and_shred_are_cleaned_without_data_loss(box: Path) -> None:
    (box / "a.db.enc.tmp").write_bytes(b"halb")
    # Absturz mitten im Überschreiben: Klartext liegt als .shred vor
    dl.lock(data_dir=box)
    (box / "x.db.shred").write_bytes(b"REST")
    dl.lock(data_dir=box)
    assert not (box / "a.db.enc.tmp").exists()
    assert not (box / "x.db.shred").exists()
    dl.unlock(PASS, data_dir=box)
    assert (box / "b.db").read_bytes() == b"GEHEIM-B"


def test_interrupted_unlock_can_resume(box: Path) -> None:
    dl.lock(data_dir=box)
    (box / "b.db").write_bytes(b"GEHEIM-B")  # schon entschlüsselt, .enc noch da
    assert dl.unlock(PASS, data_dir=box) == 4
    assert _enc(box) == []


def test_unlock_refuses_conflicting_plaintext(box: Path) -> None:
    dl.lock(data_dir=box)
    (box / "b.db").write_bytes(b"ANDERS")
    with pytest.raises(dl.DatalockError):
        dl.unlock(PASS, data_dir=box)
    assert (box / "b.db").read_bytes() == b"ANDERS"
    assert (box / "a.db.enc").exists()


def test_tampered_file_fails_authentication(box: Path) -> None:
    dl.lock(data_dir=box)
    p = box / "b.db.enc"
    raw = bytearray(p.read_bytes())
    raw[-1] ^= 0x01
    p.write_bytes(bytes(raw))
    with pytest.raises(dl.DatalockError):
        dl.unlock(PASS, data_dir=box)
    assert not (box / "a.db").exists()  # nichts angefasst
    assert (box / "a.db.enc").exists()


def test_renamed_file_fails_authentication(box: Path) -> None:
    dl.lock(data_dir=box)
    (box / "b.db.enc").replace(box / "c.db.enc")
    with pytest.raises(dl.DatalockError):
        dl.unlock(PASS, data_dir=box)


def test_empty_passphrase_rejected(tmp_path: Path) -> None:
    with pytest.raises(dl.DatalockError):
        dl.init("", data_dir=tmp_path)
    with pytest.raises(dl.DatalockError):
        dl.init("   ", data_dir=tmp_path)
    dl.init(PASS, data_dir=tmp_path)
    with pytest.raises(dl.DatalockError):
        dl.unlock("", data_dir=tmp_path)


def test_lock_without_init_raises(tmp_path: Path) -> None:
    (tmp_path / "a.db").write_bytes(b"x")
    with pytest.raises(dl.DatalockError):
        dl.lock(data_dir=tmp_path)
    assert (tmp_path / "a.db").exists()


def test_init_twice_refused(box: Path) -> None:
    with pytest.raises(dl.DatalockError):
        dl.init(PASS, data_dir=box)


def test_default_dir_is_config_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    (tmp_path / "x.db").write_bytes(b"1")
    dl.init(PASS)
    assert dl.lock() == 1
    assert dl.is_locked()
    assert dl.unlock(PASS) == 1


def test_cli_roundtrip(tmp_path, monkeypatch) -> None:
    from click.testing import CliRunner

    from openjarvis.cli.datalock_cmd import datalock

    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    (tmp_path / "x.db").write_bytes(b"1")
    r = CliRunner()
    assert r.invoke(datalock, ["init"], input="pw1\npw1\n").exit_code == 0
    assert r.invoke(datalock, ["lock"]).exit_code == 0
    assert "GESPERRT" in r.invoke(datalock, ["status"]).output
    assert r.invoke(datalock, ["unlock"], input="falsch\n").exit_code != 0
    assert r.invoke(datalock, ["unlock"], input="pw1\n").exit_code == 0
    assert "ENTSPERRT" in r.invoke(datalock, ["status"]).output
