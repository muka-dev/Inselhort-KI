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
    import base64
    import json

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
    import base64
    import json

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


# --- Crypto-Erase nach Fehlversuchen (Aufgabe 9) ---------------------------

SENTENCE = "ICH WEISS, DASS DIE DATEN DANN VERLOREN SIND"


def _fails(d: Path, n: int, pw: str = "falsch") -> None:
    for _ in range(n):
        with pytest.raises(dl.DatalockError):
            dl.unlock(pw, data_dir=d)


def _arm(d: Path, n: int) -> None:
    dl.set_crypto_erase(n, PASS, SENTENCE, data_dir=d)


def test_erase_disabled_by_default(box: Path) -> None:
    dl.lock(data_dir=box)
    _fails(box, 30)
    assert (box / "datalock-key.json").exists()
    assert dl.unlock(PASS, data_dir=box) == 4
    assert dl.crypto_erase_after(box) == 0


def test_erase_after_n_failures_removes_key_file(box: Path) -> None:
    dl.lock(data_dir=box)
    _arm(box, 3)
    _fails(box, 2)
    assert (box / "datalock-key.json").exists()
    with pytest.raises(dl.DatalockError, match="unwiederbringlich"):
        dl.unlock("falsch", data_dir=box)
    assert not (box / "datalock-key.json").exists()
    assert _enc(box)  # .enc bleiben, nutzlos
    import json

    line = (box / "datalock-erase.log").read_text(encoding="utf-8").splitlines()[0]
    assert {"ts", "reason"} <= set(json.loads(line))


def test_success_resets_failure_counter(box: Path) -> None:
    dl.lock(data_dir=box)
    _arm(box, 3)
    _fails(box, 2)
    assert dl.failure_count(box) == 2
    assert dl.unlock(PASS, data_dir=box) == 4
    assert dl.failure_count(box) == 0
    dl.lock(data_dir=box)
    _fails(box, 2)  # wieder nur 2, kein Löschen
    assert (box / "datalock-key.json").exists()


def test_enable_requires_confirmation_sentence(box: Path) -> None:
    for bad in ("", "ja", SENTENCE.lower(), SENTENCE + " "):
        with pytest.raises(dl.DatalockError):
            dl.set_crypto_erase(5, PASS, bad, data_dir=box)
    assert dl.crypto_erase_after(box) == 0


def test_enable_requires_correct_passphrase(box: Path) -> None:
    with pytest.raises(dl.DatalockError, match="Falsche Passphrase"):
        dl.set_crypto_erase(5, "falsch", SENTENCE, data_dir=box)
    assert dl.crypto_erase_after(box) == 0


def test_wrong_totp_does_not_count(tmp_path, monkeypatch) -> None:
    from openjarvis.security import hostbind

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("OPENJARVIS_HOME", str(home))
    d = tmp_path / "data"
    d.mkdir()
    (d / "a.db").write_bytes(b"X")
    monkeypatch.setattr(hostbind, "host_fingerprint", lambda: "a" * 64)
    dl.init(PASS, data_dir=d)
    dl.lock(data_dir=d)
    _arm(d, 3)
    for _ in range(5):  # richtige Passphrase, anderer Host, kein/falscher Code
        with pytest.raises(dl.DatalockError):
            dl.unlock(PASS, data_dir=d, fingerprint="b" * 64, code="000000")
    assert (d / "datalock-key.json").exists()
    assert dl.failure_count(d) == 0


def test_counter_written_before_verification(box: Path, monkeypatch) -> None:
    dl.lock(data_dir=box)
    _arm(box, 5)

    def boom(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(dl, "_unwrap", boom)
    with pytest.raises(KeyboardInterrupt):
        dl.unlock("irgendwas", data_dir=box)
    assert dl.failure_count(box) == 1
    monkeypatch.setattr(dl, "_unwrap", boom)
    with pytest.raises(KeyboardInterrupt):
        dl.unlock("irgendwas", data_dir=box)
    assert dl.failure_count(box) == 2


def test_after_erase_unlock_reports_erased(box: Path) -> None:
    dl.lock(data_dir=box)
    _arm(box, 3)
    _fails(box, 2)
    with pytest.raises(dl.DatalockError):
        dl.unlock("falsch", data_dir=box)
    assert dl.is_erased(box)
    for pw in ("falsch", PASS):
        with pytest.raises(dl.DatalockError, match="vernichtet") as ei:
            dl.unlock(pw, data_dir=box)
        assert "Falsche Passphrase" not in str(ei.value)


def test_erase_range_validation(box: Path) -> None:
    for bad in (1, 2, 21, -1, 100):
        with pytest.raises(dl.DatalockError):
            dl.set_crypto_erase(bad, PASS, SENTENCE, data_dir=box)
    _arm(box, 3)
    _arm(box, 20)
    dl.set_crypto_erase(0, PASS, "", data_dir=box)  # ausschalten
    assert dl.crypto_erase_after(box) == 0


def test_erase_overwrites_before_delete(box: Path, monkeypatch) -> None:
    dl.lock(data_dir=box)
    _arm(box, 3)
    size = (box / "datalock-key.json").stat().st_size
    seen: list[bytes] = []
    real = Path.unlink

    def spy(self, *a, **k):
        if self.name == "datalock-key.json":
            seen.append(self.read_bytes())
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", spy)
    _fails(box, 3)
    assert seen == [b"\x00" * size]


def test_cli_crypto_erase_flow(tmp_path, monkeypatch) -> None:
    from click.testing import CliRunner

    from openjarvis.cli.datalock_cmd import datalock

    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    r = CliRunner()
    assert r.invoke(datalock, ["init"], input="pw1\npw1\n").exit_code == 0
    bad = r.invoke(datalock, ["crypto-erase", "--nach", "5"], input="nein\npw1\n")
    assert bad.exit_code != 0
    bad = r.invoke(
        datalock, ["crypto-erase", "--nach", "2"], input=f"{SENTENCE}\npw1\n"
    )
    assert bad.exit_code != 0
    ok = r.invoke(datalock, ["crypto-erase", "--nach", "5"], input=f"{SENTENCE}\npw1\n")
    assert ok.exit_code == 0, ok.output
    assert "Papier" in ok.output
    st = r.invoke(datalock, ["status"]).output
    assert "Crypto-Erase: nach 5" in st and "Fehlversuche: 0" in st


# --- Fix-Runde 1 ---------------------------------------------------------

NEW_SENTENCE = "ICH WEISS, DASS ALTE DATEN UNBRAUCHBAR BLEIBEN"


def _erase_now(d: Path, n: int = 3) -> None:
    dl.lock(data_dir=d)
    _arm(d, n)
    for i in range(n):
        with pytest.raises(dl.DatalockError):
            dl.unlock("falsch", data_dir=d)


def test_init_after_erase_refused_without_force(box: Path) -> None:
    _erase_now(box)
    with pytest.raises(dl.DatalockError, match="neu-anlegen"):
        dl.init(PASS, data_dir=box)
    assert not (box / "datalock-key.json").exists()


def test_init_with_old_enc_refused_without_force(box: Path) -> None:
    dl.lock(data_dir=box)
    (box / "datalock-key.json").unlink()
    with pytest.raises(dl.DatalockError):
        dl.init(PASS, data_dir=box)
    dl.init(PASS, data_dir=box, force_new=True)
    assert (box / "datalock-key.json").exists()


def test_fresh_vault_after_erase_resets_and_survives_wrong_passphrase(
    box: Path,
) -> None:
    _erase_now(box)
    dl.init("neu", data_dir=box, force_new=True)
    assert not dl.is_erased(box)
    assert (box / "datalock-erase.log.alt").exists()
    assert not (box / "datalock-erase.log").exists()
    assert dl.crypto_erase_after(box) == 0
    assert dl.failure_count(box) == 0
    with pytest.raises(dl.DatalockError, match="Falsche Passphrase"):
        dl.unlock("falsch", data_dir=box)
    assert (box / "datalock-key.json").exists()


def test_cli_init_neu_anlegen_needs_sentence(tmp_path, monkeypatch) -> None:
    from click.testing import CliRunner

    from openjarvis.cli.datalock_cmd import datalock

    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    r = CliRunner()
    assert r.invoke(datalock, ["init"], input="pw1\npw1\n").exit_code == 0
    dl.set_crypto_erase(3, "pw1", SENTENCE)
    for _ in range(3):
        with pytest.raises(dl.DatalockError):
            dl.unlock("falsch")
    assert r.invoke(datalock, ["init"], input="pw2\npw2\n").exit_code != 0
    bad = r.invoke(datalock, ["init", "--neu-anlegen"], input="nein\npw2\npw2\n")
    assert bad.exit_code != 0
    assert not (tmp_path / "datalock-key.json").exists()
    ok = r.invoke(
        datalock, ["init", "--neu-anlegen"], input=f"{NEW_SENTENCE}\npw2\npw2\n"
    )
    assert ok.exit_code == 0, ok.output
    assert (tmp_path / "datalock-key.json").exists()


def test_parallel_wrong_attempts_at_threshold_erase_once(box: Path) -> None:
    import threading

    dl.lock(data_dir=box)
    _arm(box, 4)
    _fails(box, 2)  # N-2; zwei parallele Versuche erreichen die Schwelle
    errors: list[BaseException] = []
    msgs: list[str] = []

    def attempt() -> None:
        try:
            dl.unlock("falsch", data_dir=box)
        except dl.DatalockError as exc:
            msgs.append(str(exc))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    ts = [threading.Thread(target=attempt) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errors == []
    assert not (box / "datalock-key.json").exists()
    log = (box / "datalock-erase.log").read_text(encoding="utf-8").splitlines()
    assert len(log) == 1
    assert len(msgs) == 3
    assert sum("Zu viele Fehlversuche" in m for m in msgs) == 1


def test_parallel_wrong_attempts_not_undercounted(box: Path) -> None:
    import threading

    dl.lock(data_dir=box)
    _arm(box, 20)
    errors: list[BaseException] = []

    def attempt() -> None:
        try:
            dl.unlock("falsch", data_dir=box)
        except dl.DatalockError:
            pass
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    ts = [threading.Thread(target=attempt) for _ in range(10)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errors == []
    assert dl.failure_count(box) == 10
    assert not (box / "datalock-state.lock").exists()


def test_stale_lock_is_broken(box: Path) -> None:
    dl.lock(data_dir=box)
    _arm(box, 5)
    lk = box / "datalock-state.lock"
    lk.write_bytes(b"")
    old = lk.stat().st_mtime - 60
    os.utime(lk, (old, old))
    with pytest.raises(dl.DatalockError, match="Falsche"):
        dl.unlock("falsch", data_dir=box)
    assert dl.failure_count(box) == 1


def test_erase_is_idempotent(box: Path) -> None:
    _erase_now(box)
    dl._erase_key(box, "nochmal")  # kein FileNotFoundError
    assert len((box / "datalock-erase.log").read_text().splitlines()) == 1
    with pytest.raises(dl.DatalockError, match="vernichtet"):
        dl.unlock(PASS, data_dir=box)


def test_marker_written_before_overwrite(box: Path, monkeypatch) -> None:
    dl.lock(data_dir=box)
    _arm(box, 3)
    real_open = open

    def crashing(path, mode="r", *a, **k):
        if str(path).endswith("datalock-key.json") and "r+b" in mode:
            raise OSError("Platte weg")
        return real_open(path, mode, *a, **k)

    monkeypatch.setattr("builtins.open", crashing)
    with pytest.raises(dl.DatalockError, match="vernichtet"):
        dl._erase_key(box, "test")
    monkeypatch.undo()
    assert (box / "datalock-erase.log").exists()  # Marke vorher geschrieben
    assert not (box / "datalock-key.json").exists()  # unlink trotzdem erfolgt


def test_interrupted_erase_is_finished_by_next_unlock(box: Path) -> None:
    dl.lock(data_dir=box)
    (box / "datalock-erase.log").write_text('{"ts":"x","reason":"y"}\n')
    assert (box / "datalock-key.json").exists()
    with pytest.raises(dl.DatalockError, match="vernichtet"):
        dl.unlock(PASS, data_dir=box)
    assert not (box / "datalock-key.json").exists()


# --- Fix-Runde 2 ---------------------------------------------------------


def test_lock_treats_permission_error_as_busy(box: Path, monkeypatch) -> None:
    real = os.open
    calls = {"n": 0}

    def flaky(path, flags, *a, **k):
        if str(path).endswith("datalock-state.lock") and calls["n"] < 3:
            calls["n"] += 1
            raise PermissionError(13, "Zugriff verweigert")
        return real(path, flags, *a, **k)

    monkeypatch.setattr(os, "open", flaky)
    dl.lock(data_dir=box)
    _arm(box, 5)
    with pytest.raises(dl.DatalockError, match="Falsche"):
        dl.unlock("falsch", data_dir=box)
    assert dl.failure_count(box) == 1
    assert calls["n"] == 3


def test_lock_release_only_removes_own_nonce(box: Path) -> None:
    lk = box / "datalock-state.lock"
    with dl._state_lock(box):
        assert lk.exists()
        lk.write_text("fremd:1234")  # jemand hat unsere Sperre gebrochen
    assert lk.read_text() == "fremd:1234"  # fremde Sperre bleibt
    lk.unlink()


def test_stale_lock_with_changing_nonce_not_broken(box: Path, monkeypatch) -> None:
    lk = box / "datalock-state.lock"
    lk.write_text("a:1")
    old = lk.stat().st_mtime - 120
    os.utime(lk, (old, old))
    import itertools

    cnt = itertools.count()  # Inhalt wechselt bei jeder Lesung
    monkeypatch.setattr(dl, "_read_lock", lambda p: f"n:{next(cnt)}")
    monkeypatch.setattr(dl, "_LOCK_WAIT", 0.2)
    with pytest.raises(dl.DatalockError, match="gesperrt"):
        with dl._state_lock(box):
            pass
    assert lk.exists()


def test_init_crash_after_key_write_does_not_erase_new_vault(box: Path) -> None:
    _erase_now(box)
    stale_log = (box / "datalock-erase.log").read_text(encoding="utf-8")
    dl.init("neu", data_dir=box, force_new=True)
    (box / "datalock-erase.log").write_text(stale_log, encoding="utf-8")  # Absturz-Rest
    assert not dl.is_erased(box)
    with pytest.raises(dl.DatalockError, match="Falsche"):
        dl.unlock("falsch", data_dir=box)
    assert (box / "datalock-key.json").exists()


def test_init_crash_during_retire_writes_no_key_and_can_retry(
    box: Path, monkeypatch
) -> None:
    _erase_now(box)

    def boom(d):
        raise OSError("Absturz")

    monkeypatch.setattr(dl, "_retire_erase_state", boom)
    with pytest.raises(OSError):
        dl.init("neu", data_dir=box, force_new=True)
    assert not (box / "datalock-key.json").exists()
    monkeypatch.undo()
    dl.init("neu", data_dir=box, force_new=True)
    assert (box / "datalock-key.json").exists()


def test_threshold_read_under_lock(box: Path, monkeypatch) -> None:
    dl.lock(data_dir=box)
    _arm(box, 3)
    seen: list[bool] = []
    real = dl._read_state_strict

    def spy(d):
        seen.append((Path(d) / "datalock-state.lock").exists())
        return real(d)

    monkeypatch.setattr(dl, "_read_state_strict", spy)
    with pytest.raises(dl.DatalockError):
        dl.unlock("falsch", data_dir=box)
    assert seen and all(seen)


# --- Fix-Runde 3 ---------------------------------------------------------


def _fake_clock(monkeypatch):
    import types

    t = [1000.0]

    def sleep(x):
        t[0] += x

    monkeypatch.setattr(
        dl,
        "time",
        types.SimpleNamespace(
            monotonic=lambda: t[0],
            time=lambda: t[0],
            sleep=sleep,
            strftime=__import__("time").strftime,
        ),
    )
    return t


def test_unwritable_dir_fails_fast(box: Path, monkeypatch) -> None:
    t = _fake_clock(monkeypatch)

    def deny(path, flags, *a, **k):
        raise PermissionError(13, "Zugriff verweigert")

    monkeypatch.setattr(os, "open", deny)
    with pytest.raises(dl.DatalockError, match="nicht beschreibbar"):
        with dl._state_lock(box):
            pass
    assert t[0] - 1000.0 < 5


def test_other_oserror_raises_immediately(box: Path, monkeypatch) -> None:
    import errno

    t = _fake_clock(monkeypatch)

    def full(path, flags, *a, **k):
        raise OSError(errno.ENOSPC, "Kein Speicherplatz mehr")

    monkeypatch.setattr(os, "open", full)
    with pytest.raises(dl.DatalockError, match="Sperrdatei .*Speicherplatz"):
        with dl._state_lock(box):
            pass
    assert t[0] == 1000.0


def test_real_contention_still_retries(box: Path) -> None:
    import threading

    order: list[str] = []
    with dl._state_lock(box):

        def other():
            with dl._state_lock(box):
                order.append("zweiter")

        th = threading.Thread(target=other)
        th.start()
        th.join(0.3)
        assert th.is_alive()  # wartet
        order.append("erster")
    th.join(5)
    assert order == ["erster", "zweiter"]


def test_transient_state_read_error_is_retried_and_counted(
    box: Path, monkeypatch
) -> None:
    dl.lock(data_dir=box)
    _arm(box, 5)
    real = Path.read_text
    n = {"i": 0}

    def flaky(self, *a, **k):
        if self.name == "datalock-state.json" and n["i"] < 2:
            n["i"] += 1
            raise PermissionError(13, "geteilt")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", flaky)
    monkeypatch.setattr(dl.time, "sleep", lambda x: None)
    with pytest.raises(dl.DatalockError, match="Falsche"):
        dl.unlock("falsch", data_dir=box)
    monkeypatch.undo()
    assert dl.failure_count(box) == 1


def test_persistent_state_read_error_does_not_verify_or_count(
    box: Path, monkeypatch
) -> None:
    dl.lock(data_dir=box)
    _arm(box, 5)
    real = Path.read_text

    def broken(self, *a, **k):
        if self.name == "datalock-state.json":
            raise PermissionError(13, "geteilt")
        return real(self, *a, **k)

    def no_verify(*a, **k):
        raise AssertionError("darf nicht geprüft werden")

    monkeypatch.setattr(Path, "read_text", broken)
    monkeypatch.setattr(dl, "_unwrap", no_verify)
    monkeypatch.setattr(dl.time, "sleep", lambda x: None)
    with pytest.raises(dl.DatalockError, match="nicht lesbar"):
        dl.unlock(PASS, data_dir=box)
    monkeypatch.undo()
    assert dl.failure_count(box) == 0


@pytest.mark.parametrize("content", ["{kaputt", "[1, 2]"])
def test_corrupt_state_file_fails_closed(tmp_path, content):
    dl.init(PASS, data_dir=tmp_path)
    (tmp_path / "datalock-state.json").write_text(content, encoding="utf-8")
    with pytest.raises(dl.DatalockError, match="beschädigt"):
        dl.unlock(PASS, data_dir=tmp_path)
    assert (tmp_path / "datalock-key.json").stat().st_size > 0
