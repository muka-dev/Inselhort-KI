"""Gefährliche Werkzeuge sind standardmäßig gesperrt.

Werkzeuge, die Befehle ausführen, Dateien lesen/schreiben oder ins Netz gehen
(``shell_exec``, ``file_read``, ``web_search`` ...), stehen dem Chat erst zur
Verfügung, wenn der Nutzer sie bewusst freigibt:

1. **Doppeltes Opt-in**: zwei getrennte Bestätigungssätze, die wörtlich
   eingegeben werden müssen.
2. **Zwei-Faktor-Code (TOTP, RFC 6238)**: ein 6-stelliger Code aus einer
   Authenticator-App.

Die Freigabe läuft nur über das Terminal (``jarvis restricted-tools``), nicht
über HTTP, und gilt zeitlich begrenzt. Sperren ist jederzeit ohne Code möglich.
Der Zustand liegt im Konfigurationsordner und wird bei jedem Aufruf neu
gelesen, eine Sperre wirkt also sofort.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
from pathlib import Path
from typing import Any, Iterable, List, Tuple
from urllib.parse import quote

from openjarvis.core.paths import get_config_dir

RESTRICTED_TOOLS = frozenset(
    {
        "shell_exec",
        "code_interpreter",
        "file_read",
        "file_write",
        "apply_patch",
        "web_search",
        "http_request",
        "git_commit",
        "browser",
        "browser_navigate",
        "browser_click",
        "browser_type",
        "browser_screenshot",
        "browser_extract",
        "browser_axtree",
    }
)

ACK_FIRST = "ICH WILL WERKZEUGE FREIGEBEN"
ACK_SECOND = "ICH HABE DIE RISIKEN VERSTANDEN"

DEFAULT_UNLOCK_HOURS = 8
MAX_UNLOCK_HOURS = 24
_TOTP_STEP = 30
_TOTP_DIGITS = 6
_MAX_FAILURES = 5
_LOCKOUT_SECONDS = 300

DENIED_MESSAGE = (
    "Dieses Werkzeug ist gesperrt. Freigabe nur im Terminal mit "
    "'jarvis restricted-tools unlock' (doppelte Bestätigung und 2FA-Code)."
)


class RestrictedToolsError(RuntimeError):
    """Freigabe oder Einrichtung abgelehnt."""


def _state_file() -> Path:
    return get_config_dir() / "restricted-tools.json"


def _totp_file() -> Path:
    return get_config_dir() / "restricted-tools-2fa.json"


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:  # pragma: no cover - Windows ignores most modes
        pass
    tmp.replace(path)


# ---------------------------------------------------------------------------
# TOTP (RFC 6238, nur Standardbibliothek)
# ---------------------------------------------------------------------------


def _hotp(secret_b32: str, counter: int) -> str:
    key = base64.b32decode(secret_b32, casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**_TOTP_DIGITS)).zfill(_TOTP_DIGITS)


def totp_now(secret_b32: str, at: float | None = None) -> str:
    """Aktueller Code (für Tests und Authenticator-Abgleich)."""
    return _hotp(secret_b32, int((at if at is not None else time.time()) // _TOTP_STEP))


def _matching_step(secret_b32: str, code: str, now: float) -> int | None:
    code = (code or "").strip().replace(" ", "")
    if len(code) != _TOTP_DIGITS or not code.isdigit():
        return None
    step = int(now // _TOTP_STEP)
    for candidate in (step, step - 1, step + 1):
        if hmac.compare_digest(_hotp(secret_b32, candidate), code):
            return candidate
    return None


def _check_lockout(data: dict[str, Any], now: float) -> None:
    until = float(data.get("locked_until", 0) or 0)
    if until > now:
        raise RestrictedToolsError(
            f"Zu viele falsche Codes. Bitte in {int(until - now)} s erneut versuchen."
        )


def _verify_code(code: str, *, now: float | None = None) -> None:
    """Prüft den Code, zählt Fehlversuche und verhindert Wiederverwendung."""
    now = time.time() if now is None else now
    data = _read(_totp_file())
    if not data.get("secret") or not data.get("confirmed"):
        raise RestrictedToolsError(
            "2FA ist nicht eingerichtet. Zuerst 'jarvis restricted-tools setup'."
        )
    _check_lockout(data, now)
    step = _matching_step(str(data["secret"]), code, now)
    if step is None or step <= int(data.get("last_step", -1)):
        failures = int(data.get("failures", 0)) + 1
        data["failures"] = failures
        if failures >= _MAX_FAILURES:
            data["failures"] = 0
            data["locked_until"] = now + _LOCKOUT_SECONDS
        _write(_totp_file(), data)
        raise RestrictedToolsError("Der 2FA-Code ist falsch oder schon benutzt.")
    data["failures"] = 0
    data["last_step"] = step
    _write(_totp_file(), data)


def begin_setup(account: str = "InselHort") -> Tuple[str, str]:
    """Neues Geheimnis erzeugen (noch unbestätigt). Gibt (Geheimnis, otpauth-URI)."""
    existing = _read(_totp_file())
    if existing.get("confirmed"):
        raise RestrictedToolsError(
            "2FA ist schon eingerichtet. Zum Zurücksetzen die Datei "
            f"{_totp_file()} bewusst von Hand löschen."
        )
    secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
    _write(_totp_file(), {"secret": secret, "confirmed": False})
    uri = (
        f"otpauth://totp/{quote('InselHort')}:{quote(account)}"
        f"?secret={secret}&issuer={quote('InselHort')}&digits={_TOTP_DIGITS}"
        f"&period={_TOTP_STEP}"
    )
    return secret, uri


def confirm_setup(code: str, *, now: float | None = None) -> None:
    """Einrichtung mit einem gültigen Code aus der App abschließen."""
    now = time.time() if now is None else now
    data = _read(_totp_file())
    if not data.get("secret") or data.get("confirmed"):
        raise RestrictedToolsError("Keine offene 2FA-Einrichtung.")
    step = _matching_step(str(data["secret"]), code, now)
    if step is None:
        raise RestrictedToolsError(
            "Der Code stimmt nicht. Einrichtung nicht bestätigt."
        )
    data.update(confirmed=True, last_step=step, failures=0)
    _write(_totp_file(), data)


# ---------------------------------------------------------------------------
# Freigabe
# ---------------------------------------------------------------------------


def restricted_unlocked(*, now: float | None = None) -> bool:
    """True nur bei gültiger, nicht abgelaufener Freigabe. Standard: False."""
    now = time.time() if now is None else now
    state = _read(_state_file())
    if state.get("unlocked") is not True:
        return False
    try:
        return float(state.get("until", 0)) > now
    except (TypeError, ValueError):
        return False


def unlock(
    *,
    ack_first: str,
    ack_second: str,
    code: str,
    hours: float = DEFAULT_UNLOCK_HOURS,
    now: float | None = None,
) -> float:
    """Werkzeuge freigeben. Beide Sätze und der 2FA-Code müssen stimmen."""
    now = time.time() if now is None else now
    if ack_first.strip() != ACK_FIRST:
        raise RestrictedToolsError("Erste Bestätigung stimmt nicht.")
    if ack_second.strip() != ACK_SECOND:
        raise RestrictedToolsError("Zweite Bestätigung stimmt nicht.")
    if not 0 < hours <= MAX_UNLOCK_HOURS:
        raise RestrictedToolsError(f"Dauer: höchstens {MAX_UNLOCK_HOURS} Stunden.")
    _verify_code(code, now=now)
    until = now + hours * 3600
    _write(_state_file(), {"unlocked": True, "until": until})
    return until


def lock() -> None:
    """Sofort sperren, ohne Code."""
    _write(_state_file(), {"unlocked": False, "until": 0})


def status(*, now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    state = _read(_state_file())
    return {
        "unlocked": restricted_unlocked(now=now),
        "until": state.get("until", 0) if restricted_unlocked(now=now) else 0,
        "twofa_ready": bool(_read(_totp_file()).get("confirmed")),
    }


# ---------------------------------------------------------------------------
# Durchsetzung
# ---------------------------------------------------------------------------


def is_restricted(name: str) -> bool:
    return name in RESTRICTED_TOOLS


def is_allowed(name: str) -> bool:
    """Darf dieses Werkzeug jetzt benutzt werden?"""
    return not is_restricted(name) or restricted_unlocked()


def filter_tool_names(names: Iterable[str]) -> List[str]:
    """Gesperrte Namen entfernen, solange keine gültige Freigabe besteht."""
    names = list(names)
    if restricted_unlocked():
        return names
    return [n for n in names if not is_restricted(n)]
