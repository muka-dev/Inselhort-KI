"""Netzwächter: kein Ausgang ohne 2FA-Freigabe."""

from __future__ import annotations

import _socket
import asyncio
import json
import socket
import time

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


def _gai(table: dict[str, str]):
    def fake(host, *a, **k):
        return [(2, 1, 6, "", (table[host], 0))]

    return fake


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
    monkeypatch.setattr(
        egress.socket, "getaddrinfo", _gai({"example.com": "93.184.216.34"})
    )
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


# ---------------------------------------------------------------------------
# Fix-Runde 1
# ---------------------------------------------------------------------------

BLOCKED = ("203.0.113.5", 443)  # TEST-NET-3, nie geroutet


@pytest.fixture
def calls(monkeypatch):
    seen: list = []
    orig = egress._check

    def spy(sock, address):
        seen.append(address)
        return orig(sock, address)

    monkeypatch.setattr(egress, "_check", spy)
    return seen


def _chain(exc: BaseException):
    while exc is not None:
        yield exc
        exc = exc.__cause__ or exc.__context__


def test_asyncio_open_connection_blocked(home, calls):
    egress.install_guard()

    async def main():
        await asyncio.wait_for(asyncio.open_connection(*BLOCKED), timeout=3)

    # Standard-Ereignisschleife der Plattform (Windows: ProactorEventLoop)
    with pytest.raises(egress.EgressBlocked):
        asyncio.run(main())
    assert BLOCKED in calls


def test_httpx_async_client_blocked(home, calls):
    httpx = pytest.importorskip("httpx")
    egress.install_guard()

    async def main():
        async with httpx.AsyncClient(timeout=3) as c:
            await c.get("http://203.0.113.5:443/")

    with pytest.raises(Exception) as ei:
        asyncio.run(main())
    assert any(isinstance(e, egress.EgressBlocked) for e in _chain(ei.value))
    assert BLOCKED in calls


def test_asyncio_loopback_still_works(home):
    egress.install_guard()

    async def main():
        server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.close()
        server.close()

    asyncio.run(main())


def test_uninstall_restores_asyncio_paths(home):
    import asyncio.windows_events as we  # nur unter Windows

    orig = we.IocpProactor.connect
    egress.install_guard()
    assert we.IocpProactor.connect is not orig
    egress.uninstall_guard()
    assert we.IocpProactor.connect is orig


if not hasattr(asyncio, "windows_events"):
    test_uninstall_restores_asyncio_paths = pytest.mark.skip("nur Windows")(
        test_uninstall_restores_asyncio_paths
    )


def test_udp_sendto_blocked_and_loopback_allowed(home, calls):
    egress.install_guard()
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        with pytest.raises(egress.EgressBlocked):
            u.sendto(b"x", ("203.0.113.5", 53))
        u.sendto(b"x", ("127.0.0.1", 9))  # Loopback bleibt erlaubt
    finally:
        u.close()
    assert ("203.0.113.5", 53) in calls


@pytest.mark.skipif(not hasattr(socket.socket, "sendmsg"), reason="kein sendmsg")
def test_udp_sendmsg_blocked(home):
    egress.install_guard()
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        with pytest.raises(egress.EgressBlocked):
            u.sendmsg([b"x"], [], 0, ("203.0.113.5", 53))
    finally:
        u.close()


def test_asyncio_udp_blocked(home):
    egress.install_guard()

    async def main():
        loop = asyncio.get_running_loop()
        tr, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, family=socket.AF_INET
        )
        try:
            tr.sendto(b"x", ("203.0.113.5", 53))
        finally:
            tr.close()

    try:
        asyncio.run(main())
    except egress.EgressBlocked:
        pass
    assert any(
        r["host"] == "203.0.113.5" and r["allowed"] is False for r in egress.read_log()
    )


def test_cdn_ip_reresolved_and_remac(home, monkeypatch):
    secret = _enroll()
    monkeypatch.setattr(
        egress, "_resolve", lambda h: ["198.51.100.1"] if h == "cdn.example" else [h]
    )
    _allow(secret, "cdn.example")
    sock = socket.socket()
    calls_gai: list = []

    def fake_gai(host, *a, **k):
        calls_gai.append(host)
        return [(2, 1, 6, "", ("198.51.100.77", 0))]

    monkeypatch.setattr(egress.socket, "getaddrinfo", fake_gai)
    try:
        egress._check(sock, ("198.51.100.77", 443))  # neue CDN-IP: erlaubt
        assert calls_gai == ["cdn.example"]
        entry = egress.status()["allowed"][0]
        assert "198.51.100.77" in entry["ips"]
        # Eintrag blieb mit gültigem MAC erhalten (status filtert nach MAC)
        egress._check(sock, ("198.51.100.77", 443))
        assert calls_gai == ["cdn.example"]  # jetzt ohne erneute Auflösung
        # fremde IP: höchstens einmal je 30 s neu aufgelöst, dann blockiert
        with pytest.raises(egress.EgressBlocked):
            egress._check(sock, ("198.51.100.99", 443))
        with pytest.raises(egress.EgressBlocked):
            egress._check(sock, ("198.51.100.98", 443))
        assert len(calls_gai) == 1 or calls_gai.count("cdn.example") <= 2
    finally:
        sock.close()


def test_forged_entry_ignored(home):
    _enroll()
    (home / "egress.json").write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "host": "203.0.113.5",
                        "ips": ["203.0.113.5"],
                        "until": time.time() + 600,
                        "mac": "00" * 32,
                    },
                    {
                        "host": "203.0.113.6",
                        "ips": ["203.0.113.6"],
                        "until": time.time() + 600,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    assert egress.status()["allowed"] == []
    sock = socket.socket()
    try:
        with pytest.raises(egress.EgressBlocked):
            egress._check(sock, ("203.0.113.5", 443))
    finally:
        sock.close()


def test_entry_without_2fa_secret_ignored(home):
    (home / "egress.json").write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "host": "203.0.113.5",
                        "ips": [],
                        "until": time.time() + 600,
                        "mac": "x",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert egress.status()["allowed"] == []


def test_overlong_until_ignored(home):
    _enroll()
    key = egress._key()
    far = time.time() + 30 * 86400
    (home / "egress.json").write_text(
        json.dumps(
            {"entries": [egress._seal(key, "203.0.113.5", ["203.0.113.5"], far)]}
        ),
        encoding="utf-8",
    )
    assert egress.status()["allowed"] == []
    ok = time.time() + 3600
    (home / "egress.json").write_text(
        json.dumps(
            {"entries": [egress._seal(key, "203.0.113.5", ["203.0.113.5"], ok)]}
        ),
        encoding="utf-8",
    )
    assert [e["host"] for e in egress.status()["allowed"]] == ["203.0.113.5"]


def test_failed_dns_does_not_burn_code(home, monkeypatch):
    secret = _enroll()

    def boom(h):
        raise egress.EgressError("DNS kaputt")

    code = _next_code(secret)
    monkeypatch.setattr(egress, "_resolve", boom)
    with pytest.raises(egress.EgressError):
        egress.allow("nope.invalid", hours=1, code=code, ack=egress.ACK)
    monkeypatch.undo()
    monkeypatch.setenv("OPENJARVIS_HOME", str(home))
    egress.allow("203.0.113.5", hours=1, code=code, ack=egress.ACK)  # Code noch frisch


def test_audit_log_rotates(home, monkeypatch):
    monkeypatch.setattr(egress, "AUDIT_MAX_BYTES", 200)
    for i in range(10):
        egress._audit("203.0.113.5", i, False)
    assert (home / "egress-audit.jsonl.1").exists()


def test_name_allowed_but_dns_points_to_lan_blocked(home, monkeypatch):
    secret = _enroll()
    monkeypatch.setattr(
        egress, "_resolve", lambda h: ["93.184.216.34"] if h == "example.com" else [h]
    )
    _allow(secret, "example.com")
    monkeypatch.setattr(
        egress.socket, "getaddrinfo", _gai({"example.com": "192.168.1.10"})
    )
    sock = socket.socket()
    try:
        with pytest.raises(egress.EgressBlocked):
            egress._check(sock, ("example.com", 443))
    finally:
        sock.close()


def test_name_allowed_new_public_ip_is_added(home, monkeypatch):
    secret = _enroll()
    monkeypatch.setattr(
        egress, "_resolve", lambda h: ["93.184.216.34"] if h == "example.com" else [h]
    )
    _allow(secret, "example.com")
    monkeypatch.setattr(
        egress.socket, "getaddrinfo", _gai({"example.com": "93.184.216.80"})
    )
    sock = socket.socket()
    try:
        egress._check(sock, ("example.com", 443))
    finally:
        sock.close()
    assert "93.184.216.80" in egress.status()["allowed"][0]["ips"]


def test_ipv4_mapped_address_matches_ipv4_entry(home, monkeypatch):
    secret = _enroll()
    monkeypatch.setattr(
        egress, "_resolve", lambda h: ["93.184.216.34"] if h == "example.com" else [h]
    )
    _allow(secret, "example.com")
    sock = socket.socket()
    try:
        egress._check(sock, ("::ffff:93.184.216.34", 443))
        with pytest.raises(egress.EgressBlocked):
            egress._check(sock, ("::ffff:93.184.216.35", 443))
    finally:
        sock.close()
