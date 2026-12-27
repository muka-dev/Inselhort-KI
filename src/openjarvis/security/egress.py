"""Netzwächter (Ebene 4): Standard ist kein Ausgang ins Internet.

``install_guard()`` ersetzt ``socket.socket.connect``, ``connect_ex``,
``sendto`` und ``sendmsg`` (UDP ohne ``connect`` wird so ebenfalls geprüft).
Asyncio-Selektor-Schleifen enden in ``socket.connect``/``sendto`` und laufen
damit automatisch durch die Prüfung. Die Windows-Proactor-Schleife (Standard
unter Windows, auch bei uvicorn) ruft ``ConnectEx`` selbst auf und umgeht
``socket.connect``; deshalb werden dort zusätzlich ``IocpProactor.connect`` und
``IocpProactor.sendto`` umhüllt.

Regeln:

* Loopback (127.0.0.0/8, ::1, ``localhost``) und Unix-Sockets sind immer erlaubt.
* Jedes andere Ziel nur, wenn Name oder IP in einer nicht abgelaufenen,
  unverfälschten Freigabe in ``egress.json`` steht. Sonst wird ``EgressBlocked``
  geworfen, bevor ein Paket die Maschine verlässt.
* Jeder Versuch (gesperrt oder über Freigabe erlaubt) wird als eine JSON-Zeile
  in ``egress-audit.jsonl`` angehängt (bewusst keine Datenbank im Socket-Hook;
  einfache Rotation bei 1 MiB nach ``.1``).
* Freigaben (``allow``) brauchen den Satz ``ICH ERLAUBE DATENVERKEHR NACH
  DRAUSSEN`` und einen gültigen Betreiber-2FA-Code, gelten höchstens 24 Stunden
  und nur für genau diesen Host (keine Platzhalter, keine Subdomains).
  ``revoke`` braucht keinen Code.
* Eine Freigabe ist eine befristete Regel aus Name plus beobachteten IPs. Der
  Name wird bei der Freigabe aufgelöst. Trifft später eine unbekannte IP ein
  (CDN mit wechselnden Adressen), löst der Wächter jeden aktiven freigegebenen
  Namen höchstens alle 30 s neu auf; ist die IP dabei, wird sie der Freigabe
  für ihre Restlaufzeit hinzugefügt. DNS-Rebinding eines freigegebenen Namens
  bleibt ein akzeptiertes Restrisiko.
* Integrität: Jeder Eintrag trägt einen HMAC (Schlüssel aus dem Betreiber-2FA-
  Geheimnis, Kontext ``inselhort-egress-v1``) über Host, IPs und Ablauf. Einträge
  ohne gültigen HMAC, ohne eingerichtetes 2FA, abgelaufene oder mehr als 24 h in
  der Zukunft liegende Einträge zählen nicht. Der Serverprozess muss dafür die
  2FA-Datei lesen können (für das Nachtragen von IPs ebenfalls), das ist
  gewollt.

Ehrliche Grenze: Eine Wächter-Schicht in Python kann native Erweiterungen und
andere Prozesse nicht aufhalten (MCP-Server über stdio, Kanal-Brücken,
``shell_exec``/``code_interpreter``, Ollama), auch DNS-Anfragen über das
Betriebssystem nicht. ``http_request`` nutzt deshalb bei aktivem Wächter nicht den
Rust-Client, und Downloads über Ollama brauchen eine Freigabe
(``model_pull_refusal``). Die harte Schicht sind die Firewall-Skripte
``deploy/windows/egress-firewall.ps1`` und ``deploy/systemd/egress-nft.sh``.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import socket
import threading
import time
from pathlib import Path
from typing import Any

import tomllib

from openjarvis.core.paths import get_config_dir
from openjarvis.security import totp as _totp

ACK = "ICH ERLAUBE DATENVERKEHR NACH DRAUSSEN"
MAX_HOURS = 24
CACHE_SECONDS = 1.0
OLLAMA_REGISTRY = "registry.ollama.ai"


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


_CTX = b"inselhort-egress-v1"
RESOLVE_INTERVAL = 30.0
AUDIT_MAX_BYTES = 1024 * 1024


def _key() -> bytes | None:
    """MAC-Schlüssel aus dem Betreiber-2FA-Geheimnis; None ohne Einrichtung."""
    data = _totp.read_state(_totp_file())
    secret = data.get("secret") if data.get("confirmed") else None
    if not secret:
        return None
    return hmac.new(str(secret).encode("utf-8"), _CTX, hashlib.sha256).digest()


def _mac(key: bytes, host: str, ips: list[str], until: float) -> str:
    msg = json.dumps([host, sorted(ips), float(until)], separators=(",", ":"))
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).hexdigest()


def _seal(key: bytes, host: str, ips: list[str], until: float) -> dict[str, Any]:
    return {
        "host": host,
        "ips": sorted(ips),
        "until": until,
        "mac": _mac(key, host, ips, until),
    }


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


def _valid(e: dict[str, Any], key: bytes | None, now: float) -> bool:
    if key is None:
        return False
    try:
        until = float(e["until"])
        host = str(e["host"])
        ips = [str(i) for i in e.get("ips", [])]
        mac = str(e.get("mac", ""))
    except (KeyError, TypeError, ValueError):
        return False
    if until <= now or until > now + MAX_HOURS * 3600:
        return False
    return hmac.compare_digest(mac, _mac(key, host, ips, until))


def _active(
    entries: list[dict[str, Any]], key: bytes | None, now: float
) -> list[dict[str, Any]]:
    return [e for e in entries if _valid(e, key, now)]


_cache_lock = threading.Lock()
_cache: tuple[float, Path, list[dict[str, Any]], bytes | None] | None = None
_last_resolve: dict[str, float] = {}


def _invalidate_cache() -> None:
    global _cache
    with _cache_lock:
        _cache = None


def _cached_active(now: float) -> list[dict[str, Any]]:
    global _cache
    path = _state_file()
    with _cache_lock:
        c = _cache
    if c and c[1] == path and now - c[0] < CACHE_SECONDS:
        return _active(c[2], c[3], now)
    entries, key = _read_entries(), _key()
    with _cache_lock:
        _cache = (now, path, entries, key)
    return _active(entries, key, now)


def _active_now(now: float) -> list[dict[str, Any]]:
    return _active(_read_entries(), _key(), now)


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


def _canon(value: str) -> str:
    """IPv4-gemappte IPv6-Adressen (::ffff:a.b.c.d) auf IPv4 bringen."""
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return value
    mapped = getattr(ip, "ipv4_mapped", None)
    return str(mapped) if mapped else value


def _is_private_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value.split("%", 1)[0])
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _resolve(host: str) -> list[str]:
    if _is_ip(host):
        return [_canon(host)]
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise EgressError(
            f"Der Name '{host}' lässt sich nicht auflösen ({exc}). "
            "Ohne Auflösung kann keine Freigabe erteilt werden."
        ) from exc
    return sorted({_canon(str(i[4][0]).split("%", 1)[0]) for i in infos})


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
    # Erst auflösen, dann den Code verbrauchen: ein DNS-Fehler verbrennt ihn nicht.
    ips = _resolve(name)
    try:
        _totp.verify(
            _totp_file(),
            code,
            setup_hint="Zuerst 'jarvis restricted-tools setup'.",
        )
    except _totp.TotpError as exc:
        raise EgressError(str(exc)) from exc
    key = _key()
    if key is None:  # pragma: no cover - verify hat Einrichtung schon geprüft
        raise EgressError("2FA ist nicht eingerichtet.")
    until = time.time() + hours * 3600
    entries = [e for e in _read_entries() if e.get("host") != name]
    entries.append(_seal(key, name, ips, until))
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
            for e in _active_now(now)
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
    for e in _active_now(now):
        if e.get("host") == name or name in (e.get("ips") or []):
            return True
    return False


def any_allowed(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    return bool(_active_now(now))


def block_egress_configured() -> bool:
    """Liest ``[security] block_egress`` direkt aus der TOML (billig, ohne Hardware)."""
    try:
        env = os.environ.get("OPENJARVIS_CONFIG")
        path = Path(env).expanduser() if env else get_config_dir() / "config.toml"
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
        return data.get("security", {}).get("block_egress") is True
    except (OSError, ValueError, AttributeError):
        return False


def egress_blocked_by_default() -> bool:
    """Ist der Wächter in diesem Prozess aktiv oder in der Konfiguration an?"""
    return guard_installed() or block_egress_configured()


def model_pull_refusal(model: str) -> str | None:
    """Ablehnungstext für einen Modell-Download über Ollama, sonst None.

    Ollama ist ein eigener Prozess auf Loopback und lädt am Wächter vorbei.
    Deshalb braucht der Auftrag dazu eine Freigabe für die Registry.
    """
    if not egress_blocked_by_default():
        return None
    name = model.strip()
    for scheme in ("https://", "http://"):
        name = name.removeprefix(scheme)
    first, sep, _ = name.partition("/")
    # "host/ns/modell" nennt eine eigene Registry, "ns/modell" nicht.
    named = sep and ("." in first or ":" in first or first.lower() == "localhost")
    host = first.partition(":")[0] if named else OLLAMA_REGISTRY
    if host_allowed(host):
        return None
    return (
        "Der Netzwächter ist aktiv: Modelle werden nur nach einer Freigabe geladen. "
        f"Bitte zuerst 'jarvis egress allow {host}' ausführen."
    )


# ---------------------------------------------------------------------------
# Wächter
# ---------------------------------------------------------------------------

# (Objekt, Name, Original, war_eigenes_Attribut)
_patched: list[tuple[Any, str, Any, bool]] = []
_install_lock = threading.Lock()


def guard_installed() -> bool:
    return bool(_patched)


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
        try:
            if path.stat().st_size > AUDIT_MAX_BYTES:
                path.replace(path.with_name(path.name + ".1"))
        except OSError:
            pass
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


def _matches(e: dict[str, Any], name: str) -> bool:
    return e.get("host") == name or name in (_canon(str(i)) for i in e.get("ips") or [])


def _reresolve(name: str, now: float) -> bool:
    """CDN-Fall: unbekannte IP, vielleicht zu einem freigegebenen Namen gehörig."""
    if not _is_ip(name):
        return False
    for e in _cached_active(now):
        host = str(e.get("host", ""))
        if _is_ip(host):
            continue
        if now - _last_resolve.get(host, -RESOLVE_INTERVAL) < RESOLVE_INTERVAL:
            continue
        _last_resolve[host] = now
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except OSError:
            continue
        found = {_canon(str(i[4][0]).split("%", 1)[0]) for i in infos}
        if name not in found:
            continue
        key = _key()
        if key is None:
            return False
        entries = _read_entries()
        for cur in entries:
            if cur.get("host") == host and _valid(cur, key, now):
                ips = sorted(set(cur.get("ips") or []) | {name})
                cur.clear()
                cur.update(_seal(key, host, ips, float(e["until"])))
                _write_entries(entries)
                return True
    return False


def _check_name_ips(entry: dict[str, Any], name: str, port: Any, now: float) -> None:
    """Name-Freigabe: die jetzt aufgelösten IPs prüfen, nicht nur den Namen.

    Eine bekannte IP ist in Ordnung. Eine neue öffentliche IP wird wie bei CDNs
    in die Freigabe aufgenommen (neu gesiegelt). Eine neue private, Loopback-,
    Link-local- oder reservierte IP wird blockiert: sonst könnte ein
    freigegebener Name per DNS auf das Heimnetz zeigen.
    """
    try:
        infos = socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise EgressBlocked(
            f"Verbindung nach {name}:{port} blockiert: Der Name lässt sich nicht "
            "prüfen."
        ) from exc
    found = {_canon(str(i[4][0]).split("%", 1)[0]) for i in infos}
    known = {_canon(str(i)) for i in entry.get("ips") or []}
    new = found - known
    if not new:
        return
    private = sorted(i for i in new if _is_private_ip(i))
    if private:
        raise EgressBlocked(
            f"Verbindung nach {name}:{port} blockiert: Der Name zeigt auf "
            f"{private[0]}, das nicht zur Freigabe gehört."
        )
    key = _key()
    if key is None:
        raise EgressBlocked(f"Verbindung nach {name}:{port} blockiert.")
    entries = _read_entries()
    for cur in entries:
        if cur.get("host") == name and _valid(cur, key, now):
            ips = sorted(known | new)
            cur.clear()
            cur.update(_seal(key, name, ips, float(entry["until"])))
            _write_entries(entries)
            return
    raise EgressBlocked(f"Verbindung nach {name}:{port} blockiert.")


def _check(sock: Any, address: Any) -> None:
    family = getattr(sock, "family", None)
    if family == getattr(socket, "AF_UNIX", object()):
        return
    if not isinstance(address, tuple) or len(address) < 2:
        return
    host, port = str(address[0]), address[1]
    if _is_loopback(host):
        return
    now = time.time()
    name = _canon(_norm_host(host))
    matched = [e for e in _cached_active(now) if _matches(e, name)]
    if matched or _reresolve(name, now):
        if not _is_ip(name):
            for entry in matched:
                _check_name_ips(entry, name, port, now)
        _audit(host, port, True)
        return
    _audit(host, port, False)
    raise EgressBlocked(
        f"Verbindung nach {host}:{port} vom Netzwächter blockiert. "
        "Freigabe nur mit 'jarvis egress allow' (Bestätigungssatz und 2FA-Code)."
    )


def _targets() -> list[tuple[Any, str, Any]]:
    """(Objekt, Name, Funktion die aus (args, kwargs) die Zieladresse holt)."""

    def last_arg(args, kwargs):
        return kwargs.get("address", args[-1] if args else None)

    def addr_arg(args, kwargs):
        return args[0] if args else kwargs.get("address")

    def sendmsg_addr(args, kwargs):
        if "address" in kwargs:
            return kwargs["address"]
        return args[3] if len(args) > 3 else None

    def sendto_addr(args, kwargs):
        if "address" in kwargs:
            return kwargs["address"]
        return args[-1] if len(args) >= 2 else None

    def iocp_connect_addr(args, kwargs):
        return args[1] if len(args) > 1 else kwargs.get("address")

    def iocp_sendto_addr(args, kwargs):
        return kwargs.get("addr", args[3] if len(args) > 3 else None)

    items: list[tuple[Any, str, Any]] = [
        (socket.socket, "connect", addr_arg),
        (socket.socket, "connect_ex", addr_arg),
        (socket.socket, "sendto", sendto_addr),
    ]
    if hasattr(socket.socket, "sendmsg"):
        items.append((socket.socket, "sendmsg", sendmsg_addr))
    try:  # nur unter Windows vorhanden
        import asyncio.windows_events as _we

        items.append((_we.IocpProactor, "connect", iocp_connect_addr))
        items.append((_we.IocpProactor, "sendto", iocp_sendto_addr))
    except (ImportError, AttributeError):
        pass
    return items


def install_guard() -> None:
    """Aktiviert den Wächter (mehrfaches Aufrufen ist harmlos)."""
    with _install_lock:
        if _patched:
            return
        for obj, name, get_addr in _targets():
            orig = getattr(obj, name)
            own = name in vars(obj)

            def make(orig=orig, get_addr=get_addr):
                def guarded(self, *args, **kwargs):
                    addr = get_addr(args, kwargs)
                    if addr is not None:
                        # Bei IocpProactor ist das erste Argument der Socket.
                        target = args[0] if hasattr(self, "_loop") and args else self
                        _check(target, addr)
                    return orig(self, *args, **kwargs)

                return guarded

            setattr(obj, name, make())
            _patched.append((obj, name, orig, own))


def uninstall_guard() -> None:
    """Stellt die ursprünglichen Methoden wieder her (für Tests)."""
    with _install_lock:
        for obj, name, orig, own in reversed(_patched):
            if own:
                setattr(obj, name, orig)
            else:
                delattr(obj, name)
        _patched.clear()
    _invalidate_cache()
    _last_resolve.clear()
