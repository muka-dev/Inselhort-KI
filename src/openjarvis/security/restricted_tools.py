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

import json
import os
import time
from pathlib import Path
from typing import Any, Iterable, List, Tuple

from openjarvis.core.paths import get_config_dir
from openjarvis.security import totp as _totp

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
_TOTP_STEP = _totp.TOTP_STEP
_TOTP_DIGITS = _totp.TOTP_DIGITS
_MAX_FAILURES = _totp.MAX_FAILURES
_LOCKOUT_SECONDS = _totp.LOCKOUT_SECONDS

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
# TOTP (dünne Hüllen um das gemeinsame Modul security/totp.py)
# ---------------------------------------------------------------------------


_hotp = _totp._hotp


def totp_now(secret_b32: str, at: float | None = None) -> str:
    """Aktueller Code (für Tests und Authenticator-Abgleich)."""
    return _totp.totp_now(secret_b32, at)


def _verify_code(code: str, *, now: float | None = None) -> None:
    """Prüft den Code, zählt Fehlversuche und verhindert Wiederverwendung."""
    try:
        _totp.verify(
            _totp_file(),
            code,
            now=now,
            setup_hint="Zuerst 'jarvis restricted-tools setup'.",
        )
    except _totp.TotpError as exc:
        raise RestrictedToolsError(str(exc)) from exc


def begin_setup(account: str = "InselHort") -> Tuple[str, str]:
    """Neues Geheimnis erzeugen (noch unbestätigt). Gibt (Geheimnis, otpauth-URI)."""
    try:
        return _totp.begin_setup(_totp_file(), account)
    except _totp.TotpError as exc:
        raise RestrictedToolsError(str(exc)) from exc


def confirm_setup(code: str, *, now: float | None = None) -> List[str]:
    """Einrichtung abschließen. Gibt die Wiederherstellungscodes zurück (einmalig)."""
    try:
        return _totp.confirm_setup(_totp_file(), code, now=now)
    except _totp.TotpError as exc:
        raise RestrictedToolsError(str(exc)) from exc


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
