"""Netzwächter: kein Ausgang ohne 2FA-Freigabe."""

from __future__ import annotations

import json
import socket
import time

import _socket
import pytest

from openjarvis.security import egress
from openjarvis.security import restricted_tools as rt


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.delenv("OPENJARVIS_CONFIG", raising=False)
    monkeypatch.setattr(egress, "CACHE_SECONDS", 0.0)
    egress.uninstall_guard()
    try:
        yield tmp_path
    finally:
        egress.uninstall_guard()


def _enroll() -> str:
    # Einrichtung zwei Schritte in der Vergangenheit; Folgecodes liegen dann in
    # aufsteigenden Schritten innerhalb des Fensters (±1) der echten Uhr.
    now = time.time() - 60
    secret, _ = rt.begin_setup()
    rt.confirm_setup(rt.totp_now(secret, now), now=now)
    _counter[0] = 0
    return secret


_counter = [0]


def _next_code(secret: str) -> str:
    code = rt.totp_now(secret, time.time() - 30 + 30 * _counter[0])
    _counter[0] += 1
    return code


def _allow(secret: str, host: str, hours: float = 1.0) -> float:
    return egress.allow(host, hours=hours, code=_next_code(secret), ack=egress.ACK)


def test_loopback_connect_allowed(home):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    egress.install_guard()
    try:
        c = socket.create_connection(srv.getsockname(), timeout=2)
        c.close()
    finally:
        srv.close()
    assert egress.read_log() == []


def test_external_connect_blocked_by_default(home):
    egress.install_guard()
    s = socket.socket()
    try:
        with pytest.raises(egress.EgressBlocked) as ei:
            s.connect(("93.184.216.34", 443))
        assert "blockiert" in str(ei.value)
        with pytest.raises(egress.EgressBlocked):
            s.connect_ex(("93.184.216.34", 443))
    finally:
        s.close()
    with pytest.raises(egress.EgressBlocked):
        socket.create_connection(("93.184.216.34", 443), timeout=1)
    assert isinstance(egress.EgressBlocked("x"), OSError)


def test_allow_requires_totp_and_ack(home):
    with pytest.raises(egress.EgressError, match="restricted-tools setup"):
        egress.allow("93.184.216.34", hours=1, code="123456", ack=egress.ACK)
    secret = _enroll()
    with pytest.raises(egress.EgressError):
        egress.allow("93.184.216.34", hours=1, code="000000", ack="ja")
    with pytest.raises(egress.EgressError):
        egress.allow("93.184.216.34", hours=1, code="000000", ack=egress.ACK)
    with pytest.raises(egress.EgressError):
        egress.allow("93.184.216.34", hours=25, code="000000", ack=egress.ACK)
    with pytest.raises(egress.EgressError):
        egress.allow("93.184.216.34", hours=0, code="000000", ack=egress.ACK)
    assert egress.status()["allowed"] == []
    until = _allow(secret, "93.184.216.34")
    assert until > time.time()
    assert [e["host"] for e in egress.status()["allowed"]] == ["93.184.216.34"]


def test_allow_expires(home):
    secret = _enroll()
    _allow(secret, "93.184.216.34", hours=1)
    assert egress.host_allowed("93.184.216.34")
    assert not egress.host_allowed("93.184.216.34", now=time.time() + 3601)
    assert egress.status(now=time.time() + 3601)["allowed"] == []


def test_revoke_blocks_again(home, monkeypatch):
    secret = _enroll()
    _allow(secret, "93.184.216.34")
    monkeypatch.setattr(egress, "_orig_connect", None)  # nur Prüfung testen
    sock = socket.socket()
    try:
        egress._check(sock, ("93.184.216.34", 443))  # erlaubt, kein Fehler
        egress.revoke()
        with pytest.raises(egress.EgressBlocked):
            egress._check(sock, ("93.184.216.34", 443))
    finally:
        sock.close()


def test_revoke_effective_within_cache_window(home, monkeypatch):
    monkeypatch.setattr(egress, "CACHE_SECONDS", 1.0)
    secret = _enroll()
    _allow(secret, "93.184.216.34")
    sock = socket.socket()
    try:
        egress._check(sock, ("93.184.216.34", 443))
        egress.revoke("93.184.216.34")
        with pytest.raises(egress.EgressBlocked):
            egress._check(sock, ("93.184.216.34", 443))
    finally:
        sock.close()


def test_allowlist_is_host_exact(home, monkeypatch):
    secret = _enroll()
    monkeypatch.setattr(
        egress, "_resolve", lambda h: ["93.184.216.34"] if h == "example.com" else [h]
    )
    _allow(secret, "Example.COM")
    assert egress.status()["allowed"][0]["host"] == "example.com"
    sock = socket.socket()
    try:
        egress._check(sock, ("example.com", 443))
        egress._check(sock, ("93.184.216.34", 443))  # gespeicherte IP
        for other in ("sub.example.com", "evil-example.com", "93.184.216.35"):
            with pytest.raises(egress.EgressBlocked):
                egress._check(sock, (other, 443))
    finally:
        sock.close()
    with pytest.raises(egress.EgressError):
        egress.allow("*.example.com", hours=1, code="000000", ack=egress.ACK)


def test_blocked_attempt_is_audited(home):
    egress.install_guard()
    s = socket.socket()
    try:
        with pytest.raises(egress.EgressBlocked):
            s.connect(("93.184.216.34", 443))
    finally:
        s.close()
    lines = (home / "egress-audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["host"] == "93.184.216.34" and rec["port"] == 443
    assert rec["allowed"] is False and isinstance(rec["pid"], int) and rec["ts"] > 0


def test_cloud_models_need_egress_allow_too(home, monkeypatch):
    from openjarvis.server.cloud_optin import cloud_enabled, set_cloud_enabled

    set_cloud_enabled(True)
    assert cloud_enabled() is True  # block_egress aus: unverändert
    (home / "config.toml").write_text(
        "[security]\nblock_egress = true\n", encoding="utf-8"
    )
    assert cloud_enabled() is False  # kein Ausgang freigegeben
    secret = _enroll()
    _allow(secret, "93.184.216.34")
    assert cloud_enabled() is True
    assert cloud_enabled("api.example.com") is False  # anderer Host
    assert cloud_enabled("93.184.216.34") is True
    egress.revoke()
    assert cloud_enabled() is False


def test_unix_socket_allowed(home, tmp_path):
    if not hasattr(socket, "AF_UNIX"):
        pytest.skip("kein AF_UNIX")
    path = str(tmp_path / "s.sock")
    srv = socket.socket(socket.AF_UNIX)
    try:
        srv.bind(path)
    except OSError:
        srv.close()
        pytest.skip("AF_UNIX nicht nutzbar")
    srv.listen(1)
    egress.install_guard()
    c = socket.socket(socket.AF_UNIX)
    try:
        c.connect(path)
    finally:
        c.close()
        srv.close()


def test_guard_install_is_idempotent(home):
    egress.install_guard()
    first = socket.socket.connect
    egress.install_guard()
    assert socket.socket.connect is first
    egress.uninstall_guard()
    assert socket.socket.connect is _socket.socket.connect


def test_uninstall_restores_original(home):
    orig = socket.socket.connect
    orig_ex = socket.socket.connect_ex
    egress.install_guard()
    assert socket.socket.connect is not orig
    assert egress.guard_installed()
    egress.uninstall_guard()
    assert socket.socket.connect is orig
    assert socket.socket.connect_ex is orig_ex
    assert not egress.guard_installed()
