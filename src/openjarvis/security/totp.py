"""Gemeinsames TOTP-Modul (RFC 6238, nur Standardbibliothek).

Die Zustandsdatei wird als Parameter übergeben, so können Betreiber-Aktionen
und Login-Benutzer je ein eigenes Geheimnis haben. Wiederherstellungscodes
werden nur einmal im Klartext ausgegeben und als SHA-256 gespeichert.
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
from typing import Any
from urllib.parse import quote

TOTP_STEP = 30
TOTP_DIGITS = 6
MAX_FAILURES = 5
LOCKOUT_SECONDS = 300
RECOVERY_CODE_COUNT = 10


class TotpError(RuntimeError):
    """2FA-Einrichtung oder -Prüfung abgelehnt."""


def read_state(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_state(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:  # pragma: no cover - Windows ignores most modes
        pass
    tmp.replace(path)


def _hotp(secret_b32: str, counter: int) -> str:
    key = base64.b32decode(secret_b32, casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**TOTP_DIGITS)).zfill(TOTP_DIGITS)


def totp_now(secret_b32: str, at: float | None = None) -> str:
    """Aktueller Code (für Tests und Authenticator-Abgleich)."""
    return _hotp(secret_b32, int((at if at is not None else time.time()) // TOTP_STEP))


def _matching_step(secret_b32: str, code: str, now: float) -> int | None:
    code = (code or "").strip().replace(" ", "")
    if len(code) != TOTP_DIGITS or not (code.isascii() and code.isdigit()):
        return None
    step = int(now // TOTP_STEP)
    for candidate in (step, step - 1, step + 1):
        if hmac.compare_digest(_hotp(secret_b32, candidate), code):
            return candidate
    return None


def _check_lockout(data: dict[str, Any], now: float) -> None:
    until = float(data.get("locked_until", 0) or 0)
    if until > now:
        raise TotpError(
            f"Zu viele falsche Codes. Bitte in {int(until - now)} s erneut versuchen."
        )


def _hash_recovery(code: str) -> str:
    return hashlib.sha256(code.strip().lower().encode("utf-8")).hexdigest()


def verify(state_file: Path, code: str, *, now: float | None = None) -> None:
    """Prüft den Code, zählt Fehlversuche und verhindert Wiederverwendung."""
    now = time.time() if now is None else now
    data = read_state(state_file)
    if not data.get("secret") or not data.get("confirmed"):
        raise TotpError(
            "2FA ist nicht eingerichtet. Zuerst 'jarvis restricted-tools setup'."
        )
    _check_lockout(data, now)
    step = _matching_step(str(data["secret"]), code, now)
    if step is None or step <= int(data.get("last_step", -1)):
        failures = int(data.get("failures", 0)) + 1
        data["failures"] = failures
        if failures >= MAX_FAILURES:
            data["failures"] = 0
            data["locked_until"] = now + LOCKOUT_SECONDS
        write_state(state_file, data)
        raise TotpError(
            "Der 2FA-Code ist falsch oder schon benutzt. Falls der Code "
            "korrekt ist, prüfe die Uhrzeit der Box."
        )
    data["failures"] = 0
    data["last_step"] = step
    write_state(state_file, data)


def begin_setup(state_file: Path, account: str = "InselHort") -> tuple[str, str]:
    """Neues Geheimnis erzeugen (noch unbestätigt). Gibt (Geheimnis, otpauth-URI)."""
    existing = read_state(state_file)
    if existing.get("confirmed"):
        raise TotpError(
            "2FA ist schon eingerichtet. Zum Zurücksetzen die Datei "
            f"{state_file} bewusst von Hand löschen."
        )
    secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
    write_state(state_file, {"secret": secret, "confirmed": False})
    uri = (
        f"otpauth://totp/{quote('InselHort')}:{quote(account)}"
        f"?secret={secret}&issuer={quote('InselHort')}&digits={TOTP_DIGITS}"
        f"&period={TOTP_STEP}"
    )
    return secret, uri


def confirm_setup(
    state_file: Path, code: str, *, now: float | None = None
) -> list[str]:
    """Einrichtung bestätigen. Gibt die Wiederherstellungscodes zurück (einmalig)."""
    now = time.time() if now is None else now
    data = read_state(state_file)
    if not data.get("secret") or data.get("confirmed"):
        raise TotpError("Keine offene 2FA-Einrichtung.")
    step = _matching_step(str(data["secret"]), code, now)
    if step is None:
        raise TotpError(
            "Der Code stimmt nicht. Einrichtung nicht bestätigt. "
            "Prüfe auch die Uhrzeit der Box."
        )
    codes: list[str] = []
    while len(codes) < RECOVERY_CODE_COUNT:
        c = secrets.token_hex(5)
        if c not in codes:
            codes.append(c)
    data.update(
        confirmed=True,
        last_step=step,
        failures=0,
        recovery_hashes=[_hash_recovery(c) for c in codes],
    )
    write_state(state_file, data)
    return codes


def use_recovery_code(state_file: Path, code: str) -> None:
    """Wiederherstellungscode einmalig verbrauchen."""
    now = time.time()
    data = read_state(state_file)
    if not data.get("confirmed"):
        raise TotpError("2FA ist nicht eingerichtet.")
    _check_lockout(data, now)
    candidate = _hash_recovery(code or "")
    hashes = [str(h) for h in data.get("recovery_hashes", [])]
    hit = next((h for h in hashes if hmac.compare_digest(h, candidate)), None)
    if hit is None:
        failures = int(data.get("failures", 0)) + 1
        data["failures"] = failures
        if failures >= MAX_FAILURES:
            data["failures"] = 0
            data["locked_until"] = now + LOCKOUT_SECONDS
        write_state(state_file, data)
        raise TotpError("Der Wiederherstellungscode ist falsch oder schon benutzt.")
    hashes.remove(hit)
    data["recovery_hashes"] = hashes
    data["failures"] = 0
    write_state(state_file, data)
