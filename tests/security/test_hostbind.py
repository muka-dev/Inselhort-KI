"""Tests für die Host-Bindung (Ebene 5)."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest
from click.testing import CliRunner

from openjarvis.cli.datalock_cmd import datalock as cli
from openjarvis.security import datalock as dl
from openjarvis.security import hostbind
from openjarvis.security import restricted_tools as rt

PASS = "korrekt pferd batterie klammer"
FP_A = "a" * 64
FP_B = "b" * 64
MSG = (
    "Dieses System läuft auf anderer Hardware als zuvor. "
    "Zum Entsperren wird zusätzlich der 2FA-Code benötigt."
)


@pytest.fixture()
def home(tmp_path, monkeypatch) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("OPENJARVIS_HOME", str(h))
    monkeypatch.delenv("OPENJARVIS_CONFIG", raising=False)
    return h


@pytest.fixture()
def secret(home) -> str:
    now = time.time() - 60
    s, _ = rt.begin_setup()
    rt.confirm_setup(rt.totp_now(s, now), now=now)
    return s


_n = [0]


def _code(s: str) -> str:
    _n[0] += 1
    return rt.totp_now(s, time.time() - 30 + 30 * (_n[0] % 3))


@pytest.fixture()
def box(tmp_path, home, monkeypatch) -> Path:
    d = tmp_path / "data"
    d.mkdir()
    (d / "a.db").write_bytes(b"GEHEIM")
    monkeypatch.setattr(hostbind, "host_fingerprint", lambda: FP_A)
    dl.init(PASS, data_dir=d)
    dl.lock(data_dir=d)
    return d


def _snap(d: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in d.iterdir() if p.is_file()}


def test_same_host_unlocks_with_passphrase_only(box):
    assert dl.unlock(PASS, data_dir=box, fingerprint=FP_A) == 1
    assert (box / "a.db").read_bytes() == b"GEHEIM"


def test_new_host_requires_totp(box, secret):
    before = _snap(box)
    with pytest.raises(dl.DatalockError, match="anderer Hardware"):
        dl.unlock(PASS, data_dir=box, fingerprint=FP_B)
    with pytest.raises(dl.DatalockError) as e:
        dl.unlock(PASS, data_dir=box, fingerprint=FP_B)
    assert str(e.value) == MSG
    assert _snap(box) == before


def test_new_host_with_valid_code_unlocks_and_rebinds(box, secret):
    assert dl.unlock(PASS, data_dir=box, code=_code(secret), fingerprint=FP_B) == 1
    assert json.loads((box / dl.KEY_FILE).read_text())["host_fp"] == FP_B
    assert not dl.needs_host_code(data_dir=box, fingerprint=FP_B)
    assert dl.needs_host_code(data_dir=box, fingerprint=FP_A)


def test_new_host_with_wrong_code_stays_locked(box, secret):
    before = _snap(box)
    with pytest.raises(dl.DatalockError):
        dl.unlock(PASS, data_dir=box, code="000000", fingerprint=FP_B)
    assert _snap(box) == before
    assert dl.is_locked(box)


def test_new_host_without_2fa_setup_stays_locked(box, home):
    before = _snap(box)
    with pytest.raises(dl.DatalockError, match="2FA"):
        dl.unlock(PASS, data_dir=box, code="123456", fingerprint=FP_B)
    assert _snap(box) == before


def test_wrong_passphrase_does_not_consume_totp_code(box, secret):
    code = _code(secret)
    with pytest.raises(dl.DatalockError, match="Falsche Passphrase"):
        dl.unlock("falsch falsch", data_dir=box, code=code, fingerprint=FP_B)
    assert dl.unlock(PASS, data_dir=box, code=code, fingerprint=FP_B) == 1


def test_old_key_file_without_host_fp_is_bound_on_first_unlock(box):
    p = box / dl.KEY_FILE
    st = json.loads(p.read_text())
    st.pop("host_fp", None)
    p.write_text(json.dumps(st))
    assert not dl.needs_host_code(data_dir=box, fingerprint=FP_B)
    assert dl.unlock(PASS, data_dir=box, fingerprint=FP_B) == 1
    assert json.loads(p.read_text())["host_fp"] == FP_B


def test_hostbind_log_written(box, home, secret):
    dl.unlock(PASS, data_dir=box, code=_code(secret), fingerprint=FP_B)
    lines = (home / "hostbind.log").read_text().strip().splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["old_fp_prefix"] == FP_A[:8] and rec["new_fp_prefix"] == FP_B[:8]
    assert "ts" in rec


def test_host_fingerprint_is_stable_and_hex():
    a, b = hostbind.host_fingerprint(), hostbind.host_fingerprint()
    assert a == b and re.fullmatch(r"[0-9a-f]{64}", a)


def test_cli_prompts_for_code_only_when_needed(box, secret, monkeypatch):
    monkeypatch.chdir(box)
    monkeypatch.setattr(dl, "_dir", lambda d: box if d is None else Path(d))
    r = CliRunner()
    # gleicher Host: nur Passphrase
    monkeypatch.setattr(hostbind, "host_fingerprint", lambda: FP_A)
    res = r.invoke(cli, ["unlock"], input=PASS + "\n")
    assert res.exit_code == 0, res.output
    assert "2FA" not in res.output
    dl.lock(data_dir=box)
    # anderer Host: Code wird abgefragt
    monkeypatch.setattr(hostbind, "host_fingerprint", lambda: FP_B)
    res = r.invoke(cli, ["unlock"], input=PASS + "\n" + _code(secret) + "\n")
    assert res.exit_code == 0, res.output
    assert "2FA-Code" in res.output
