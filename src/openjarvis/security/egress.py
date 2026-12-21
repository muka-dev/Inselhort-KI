"""Netzwächter (Ebene 4): Standard ist kein Ausgang ins Internet.

``install_guard()`` ersetzt ``socket.socket.connect`` und ``connect_ex``. Damit
laufen auch ``socket.create_connection`` und ``asyncio``-Verbindungen durch die
Prüfung, denn sie enden in ``connect``.

Regeln:

* Loopback (127.0.0.0/8, ::1, ``localhost``) und Unix-Sockets sind immer erlaubt.
* Jedes andere Ziel nur, wenn Name oder IP in einer nicht abgelaufenen
  Freigabe in ``egress.json`` steht. Sonst wird ``EgressBlocked`` geworfen,
  bevor ein Paket die Maschine verlässt.
* Jeder Versuch (gesperrt oder über Freigabe erlaubt) wird als eine JSON-Zeile
  in ``egress-audit.jsonl`` angehängt (bewusst keine Datenbank im Socket-Hook).
* Freigaben (``allow``) brauchen den Satz ``ICH ERLAUBE DATENVERKEHR NACH
  DRAUSSEN`` und einen gültigen Betreiber-2FA-Code, gelten höchstens 24 Stunden
  und nur für genau diesen Host (keine Platzhalter, keine Subdomains). Der Name
  wird bei der Freigabe in IPs aufgelöst, beides wird gespeichert.
  ``revoke`` braucht keinen Code.

Ehrliche Grenze: Eine Wächter-Schicht in Python kann native Erweiterungen und
andere Prozesse nicht aufhalten. Die harte Schicht sind die Firewall-Skripte
``deploy/windows/egress-firewall.ps1`` und ``deploy/systemd/egress-nft.sh``.
"""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
import time
import tomllib
from pathlib import Path
from typing import Any

from openjarvis.core.paths import get_config_dir
from openjarvis.security import totp as _totp

ACK = "ICH ERLAUBE DATENVERKEHR NACH DRAUSSEN"
MAX_HOURS = 24
CACHE_SECONDS = 1.0


class EgressError(RuntimeError):
    """Freigabe abgelehnt."""


class EgressBlocked(OSError):
    """Verbindung nach draußen vom Netzwächter blockiert."""


def _state_file() -> Path:
    return get_config_dir() / "egress.json"


def _audit_file() -> Path:
    return get_config_dir() / "egress-audit.jsonl"


def _totp_file() -> Path:
    return get_config_dir() / "restricted-tools-2fa.json"


# ---------------------------------------------------------------------------
# Zustand
# ---------------------------------------------------------------------------


def _read_entries() -> list[dict[str, Any]]:
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [e for e in items if isinstance(e, dict)]


def _write_entries(entries: list[dict[str, Any]]) -> None:
    path = _state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:  # pragma: no cover
        pass
    tmp.replace(path)
    _invalidate_cache()


def _active(entries: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    out = []
    for e in entries:
        try:
            if float(e.get("until", 0)) > now:
                out.append(e)
        except (TypeError, ValueError):
            continue
    return out


_cache_lock = threading.Lock()
_cache: tuple[float, Path, list[dict[str, Any]]] | None = None


def _invalidate_cache() -> None:
    global _cache
    with _cache_lock:
        _cache = None


def _cached_active(now: float) -> list[dict[str, Any]]:
    global _cache
    path = _state_file()
    with _cache_lock:
        if _cache and _cache[1] == path and now - _cache[0] < CACHE_SECONDS:
            return _active(_cache[2], now)
    entries = _read_entries()
    with _cache_lock:
        _cache = (now, path, entries)
    return _active(entries, now)


# ---------------------------------------------------------------------------
# Freigabe
# ---------------------------------------------------------------------------


def _norm_host(host: str) -> str:
    h = (host or "").strip().lower().rstrip(".")
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    return h


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value.split("%", 1)[0])
        return True
    except ValueError:
        return False


def _resolve(host: str) -> list[str]:
    if _is_ip(host):
        return [host]
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise EgressError(
            f"Der Name '{host}' lässt sich nicht auflösen ({exc}). "
            "Ohne Auflösung kann keine Freigabe erteilt werden."
        ) from exc
    return sorted({str(i[4][0]).split("%", 1)[0] for i in infos})


def allow(host: str, *, hours: float, code: str, ack: str) -> float:
    """Erlaubt Verkehr zu genau diesem Host; gibt das Ablaufdatum zurück."""
    if ack != ACK:
        raise EgressError(f'Bestätigungssatz falsch. Tippe genau: "{ACK}"')
    name = _norm_host(host)
    if not name or any(c in name for c in " */\\") or "@" in name:
        raise EgressError("Ungültiger Host. Nur ein einzelner Name oder eine IP.")
    try:
        hours = float(hours)
    except (TypeError, ValueError) as exc:
        raise EgressError("Dauer ungültig.") from exc
    if not (0 < hours <= MAX_HOURS):
        raise EgressError(f"Die Dauer muss größer 0 und höchstens {MAX_HOURS} h sein.")
    try:
        _totp.verify(
            _totp_file(),
            code,
            setup_hint="Zuerst 'jarvis restricted-tools setup'.",
        )
    except _totp.TotpError as exc:
        raise EgressError(str(exc)) from exc
    ips = _resolve(name)
    until = time.time() + hours * 3600
    entries = [e for e in _read_entries() if e.get("host") != name]
    entries.append({"host": name, "ips": ips, "until": until})
    _write_entries(entries)
    return until


def revoke(host: str | None = None) -> None:
    """Nimmt eine Freigabe (oder alle) zurück. Kein Code nötig."""
    if host is None:
        _write_entries([])
        return
    name = _norm_host(host)
    _write_entries([e for e in _read_entries() if e.get("host") != name])


def status(now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    return {
        "guard_installed": guard_installed(),
        "allowed": [
            {"host": e.get("host"), "ips": e.get("ips", []), "until": e.get("until")}
            for e in _active(_read_entries(), now)
        ],
    }


def read_log(limit: int = 20) -> list[dict[str, Any]]:
    try:
        lines = _audit_file().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def host_allowed(host: str, now: float | None = None) -> bool:
    """True, wenn der Host aktuell ausdrücklich freigegeben ist."""
    now = time.time() if now is None else now
    name = _norm_host(host)
    for e in _active(_read_entries(), now):
        if e.get("host") == name or name in (e.get("ips") or []):
            return True
    return False


def any_allowed(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    return bool(_active(_read_entries(), now))


def block_egress_configured() -> bool:
    """Liest ``[security] block_egress`` direkt aus der TOML (billig, ohne Hardwareprüfung)."""
    try:
        env = os.environ.get("OPENJARVIS_CONFIG")
        path = Path(env).expanduser() if env else get_config_dir() / "config.toml"
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
        return data.get("security", {}).get("block_egress") is True
    except (OSError, ValueError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# Wächter
# ---------------------------------------------------------------------------

_orig_connect = None
_orig_connect_ex = None
_had_own: tuple[bool, bool] = (False, False)
_install_lock = threading.Lock()


def guard_installed() -> bool:
    return _orig_connect is not None


def _is_loopback(host: str) -> bool:
    h = _norm_host(host)
    if h == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(h.split("%", 1)[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _audit(host: str, port: Any, allowed: bool) -> None:
    try:
        path = _audit_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(
            {
                "ts": time.time(),
                "host": host,
                "port": port,
                "allowed": allowed,
                "pid": os.getpid(),
            }
        )
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:  # pragma: no cover - Protokoll darf nie die Prüfung kippen
        pass


def _check(sock: socket.socket, address: Any) -> None:
    family = getattr(sock, "family", None)
    if family == getattr(socket, "AF_UNIX", object()):
        return
    if not isinstance(address, tuple) or len(address) < 2:
        return
    host, port = str(address[0]), address[1]
    if _is_loopback(host):
        return
    now = time.time()
    name = _norm_host(host)
    for e in _cached_active(now):
        if e.get("host") == name or name in (e.get("ips") or []):
            _audit(host, port, True)
            return
    _audit(host, port, False)
    raise EgressBlocked(
        f"Verbindung nach {host}:{port} vom Netzwächter blockiert. "
        "Freigabe nur mit 'jarvis egress allow' (Bestätigungssatz und 2FA-Code)."
    )


def install_guard() -> None:
    """Aktiviert den Wächter (mehrfaches Aufrufen ist harmlos)."""
    global _orig_connect, _orig_connect_ex, _had_own
    with _install_lock:
        if _orig_connect is not None:
            return
        _had_own = (
            "connect" in socket.socket.__dict__,
            "connect_ex" in socket.socket.__dict__,
        )
        orig_connect = socket.socket.connect
        orig_connect_ex = socket.socket.connect_ex

        def guarded_connect(self, address):  # type: ignore[no-untyped-def]
            _check(self, address)
            return orig_connect(self, address)

        def guarded_connect_ex(self, address):  # type: ignore[no-untyped-def]
            _check(self, address)
            return orig_connect_ex(self, address)

        _orig_connect, _orig_connect_ex = orig_connect, orig_connect_ex
        socket.socket.connect = guarded_connect  # type: ignore[method-assign]
        socket.socket.connect_ex = guarded_connect_ex  # type: ignore[method-assign]


def uninstall_guard() -> None:
    """Stellt die ursprünglichen Methoden wieder her (für Tests)."""
    global _orig_connect, _orig_connect_ex
    with _install_lock:
        if _orig_connect is None:
            return
        for name, orig, own in (
            ("connect", _orig_connect, _had_own[0]),
            ("connect_ex", _orig_connect_ex, _had_own[1]),
        ):
            if own:
                setattr(socket.socket, name, orig)
            else:
                delattr(socket.socket, name)
        _orig_connect = _orig_connect_ex = None
    _invalidate_cache()
