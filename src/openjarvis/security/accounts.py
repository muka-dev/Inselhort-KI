"""Login-Konten: Benutzername und scrypt-Passwort-Hash in ``accounts.json``.

Passwörter werden Unicode-NFC-normalisiert. ``check_password`` rechnet auch
bei unbekanntem Benutzer einen Hash, damit die Antwortzeit nicht verrät, ob
ein Konto existiert.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import unicodedata
from pathlib import Path
from typing import Any

from openjarvis.core.paths import get_config_dir

ACCOUNTS_FILE = "accounts.json"
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024  # Obergrenze gegen Rechenlast durch Riesen-Eingaben
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
_MAXMEM = 128 * 1024 * 1024
_USERNAME_RE = re.compile(r"[a-z0-9_.-]{1,32}")
_LOCK = threading.RLock()


class AccountError(ValueError):
    """Konto-Aktion abgelehnt (Meldung ist für Menschen gedacht)."""


def valid_username(username: object) -> bool:
    return isinstance(username, str) and _USERNAME_RE.fullmatch(username) is not None


def _accounts_path() -> Path:
    return get_config_dir() / ACCOUNTS_FILE


def _normalize(password: object) -> bytes | None:
    """NFC + UTF-8; ``None`` bei leer, zu lang, nicht-String oder Surrogaten."""
    if not isinstance(password, str) or not password:
        return None
    if len(password) > MAX_PASSWORD_LENGTH:
        return None
    try:
        return unicodedata.normalize("NFC", password).encode("utf-8")
    except UnicodeEncodeError:
        return None


def _hash(password: bytes, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password, salt=salt, n=n, r=r, p=p, dklen=32, maxmem=_MAXMEM)


_BROKEN_FILE_MESSAGE = (
    "Die Konten-Datei ist beschädigt oder nicht lesbar. Es wurde nichts geändert. "
    "Datei prüfen oder Konten neu anlegen."
)


def _read() -> dict[str, Any]:
    """Konten lesen. Fehlt die Datei, gibt es keine Konten. Ist sie kaputt,
    wirft die Funktion, damit ``set_password`` nicht alle Konten überschreibt."""
    try:
        raw = _accounts_path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"users": {}}
    except OSError as exc:
        raise AccountError(_BROKEN_FILE_MESSAGE) from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise AccountError(_BROKEN_FILE_MESSAGE) from exc
    if not isinstance(data, dict) or not isinstance(data.get("users"), dict):
        raise AccountError(_BROKEN_FILE_MESSAGE)
    return data


def _write(data: dict[str, Any]) -> None:
    path = _accounts_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data))
        try:
            os.chmod(tmp, 0o600)
        except OSError:  # pragma: no cover - Windows
            pass
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def has_users() -> bool:
    return bool(_read()["users"])


def user_exists(username: str) -> bool:
    return valid_username(username) and username in _read()["users"]


def check_username(username: str) -> None:
    if not valid_username(username):
        raise AccountError(
            "Ungültiger Benutzername. Erlaubt sind 1 bis 32 Zeichen: "
            "Kleinbuchstaben a-z, Ziffern, Punkt, Unterstrich, Bindestrich."
        )


def set_password(username: str, password: str) -> None:
    """Passwort setzen oder ändern (legt das Konto bei Bedarf an)."""
    check_username(username)
    raw = _normalize(password)
    if raw is None:
        raise AccountError(
            "Das Passwort ist leer, zu lang oder enthält ungültige Zeichen."
        )
    if len(unicodedata.normalize("NFC", password)) < MIN_PASSWORD_LENGTH:
        raise AccountError(
            f"Das Passwort ist zu kurz (mindestens {MIN_PASSWORD_LENGTH} Zeichen)."
        )
    salt = secrets.token_bytes(16)
    digest = _hash(raw, salt, **_SCRYPT)
    with _LOCK:
        data = _read()
        prev = data["users"].get(username, {})
        data["users"][username] = {
            "salt": base64.b64encode(salt).decode("ascii"),
            "hash": base64.b64encode(digest).decode("ascii"),
            **_SCRYPT,
            # Neue Passwörter beenden alle bisherigen Sitzungen dieses Kontos.
            "session_epoch": _epoch_of(prev) + 1,
        }
        _write(data)


def _epoch_of(entry: object) -> int:
    value = entry.get("session_epoch", 0) if isinstance(entry, dict) else 0
    return value if isinstance(value, int) and value >= 0 else 0


def session_epoch(username: str) -> int | None:
    """Sitzungs-Epoche eines Kontos. Steigt bei jeder Passwort- oder 2FA-Änderung
    und gilt prozessübergreifend (CLI und Server lesen dieselbe Datei).
    Ist die Konten-Datei kaputt, ``None``: dann gilt keine Sitzung."""
    try:
        return _epoch_of(_read()["users"].get(username))
    except AccountError:
        return None


def revoke_sessions(username: str) -> None:
    """Beendet alle laufenden Sitzungen des Kontos (z. B. nach 2FA-Einrichtung)."""
    with _LOCK:
        data = _read()
        entry = data["users"].get(username)
        if isinstance(entry, dict):
            entry["session_epoch"] = _epoch_of(entry) + 1
            _write(data)


def create_user(username: str, password: str) -> None:
    """Neues Konto; lehnt ab, wenn es den Benutzer schon gibt."""
    check_username(username)
    if user_exists(username):
        raise AccountError(
            "Dieser Benutzer existiert schon. Passwort ändern: set-password."
        )
    set_password(username, password)


def check_password(username: str, password: str) -> bool:
    """Prüft das Passwort in konstanter Zeit; unbekannte Benutzer rechnen mit."""
    raw = _normalize(password)
    try:
        users = _read()["users"]
    except AccountError:  # kaputte Datei: wie unbekannter Benutzer behandeln
        users = {}
    entry = users.get(username) if valid_username(username) else None
    try:
        salt = base64.b64decode(entry["salt"]) if entry else b"\0" * 16
        expected = base64.b64decode(entry["hash"]) if entry else b"\0" * 32
        params = {k: int(entry[k]) for k in ("n", "r", "p")} if entry else dict(_SCRYPT)
    except (KeyError, TypeError, ValueError):
        entry, salt, expected, params = None, b"\0" * 16, b"\0" * 32, dict(_SCRYPT)
    # Ungültige Eingabe rechnet trotzdem einen Hash (gleiche Zeit).
    digest = _hash(raw if raw is not None else b"\0", salt, **params)
    return bool(entry) and raw is not None and hmac.compare_digest(digest, expected)
