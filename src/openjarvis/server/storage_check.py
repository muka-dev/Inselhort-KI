"""inselhort: Lesender Check des verschluesselten Datentraegers (LUKS2).

Aendert nichts am Datentraeger. Liest nur ``cryptsetup luksDump``. Ohne
gesetztes Geraet (``INSELHORT_LUKS_DEVICE``) meldet der Check ``nicht_konfiguriert``,
statt zu raten. Pruefregeln entsprechen software/netz/luks-pruefen.sh im Plan-Repo.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import Any, Dict, List, Optional

_DEVICE_RE = re.compile(r"/dev/[A-Za-z0-9._/-]{1,80}")


def parse_luks_dump(text: str) -> Dict[str, Any]:
    """Liest die fuer den Check noetigen Felder aus einer luksDump-Ausgabe."""
    version = re.search(r"^Version:\s+(\d+)", text, re.M)
    cipher = re.search(r"^Cipher:\s+(\S+)", text, re.M)
    mode = re.search(r"Cipher mode:\s+(\S+)", text)
    key_bits = re.search(r"Cipher key:\s+(\d+) bits", text)
    return {
        "version": int(version.group(1)) if version else None,
        "cipher": cipher.group(1) if cipher else None,
        "cipher_mode": mode.group(1) if mode else None,
        "key_bits": int(key_bits.group(1)) if key_bits else None,
        "fido2": "systemd-fido2" in text,
        "slots": len(re.findall(r"^\s+\d+: luks2", text, re.M)),
    }


def check_luks(info: Dict[str, Any]) -> Dict[str, Any]:
    """Bewertet die geparsten Felder. Gibt Status und Einzelchecks zurueck."""
    checks: List[Dict[str, Any]] = [
        {"key": "format", "ok": info["version"] == 2, "label": "LUKS2"},
        {
            "key": "cipher",
            "ok": info["cipher"] == "aes" and info["cipher_mode"] == "xts-plain64",
            "label": "AES-256-XTS",
        },
        {
            "key": "key_bits",
            "ok": info["key_bits"] == 512,
            "label": "512-Bit-Schlüssel",
        },
        {"key": "fido2", "ok": info["fido2"], "label": "FIDO2-Schlüssel eingetragen"},
        {
            "key": "slots",
            "ok": info["slots"] >= 2,
            "label": "Wiederherstellungsschlüssel vorhanden",
        },
    ]
    status = "ok" if all(c["ok"] for c in checks) else "fehler"
    return {
        "status": status,
        "checks": checks,
        "fido2_registered": info["fido2"],
        "slot_count": info["slots"],
        "has_two_slots": info["slots"] >= 2,
    }


def storage_status(device: Optional[str] = None) -> Dict[str, Any]:
    """Status des Datentraegers. Nur Lesen, kein Schreiben."""
    device = (
        device if device is not None else os.environ.get("INSELHORT_LUKS_DEVICE", "")
    )
    if not device:
        return {"status": "nicht_konfiguriert", "checks": []}
    if not _DEVICE_RE.fullmatch(device):
        return {"status": "fehler", "checks": [], "detail": "Ungültiges Gerät."}
    try:
        out = subprocess.run(
            ["cryptsetup", "luksDump", device],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {
            "status": "fehler",
            "checks": [],
            "detail": "cryptsetup nicht verfügbar.",
        }
    if out.returncode != 0:
        return {
            "status": "fehler",
            "checks": [],
            "detail": "Kein LUKS-Gerät oder nicht lesbar.",
        }
    return check_luks(parse_luks_dump(out.stdout))
