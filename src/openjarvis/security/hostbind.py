"""Host-Bindung (Ebene 5): Fingerabdruck der Hardware, auf der die Box läuft.

Der Fingerabdruck ist SHA-256 über eine Maschinen-ID (Windows ``MachineGuid``,
Linux ``/etc/machine-id``, macOS ``IOPlatformUUID``, sonst die MAC-Adresse) und
den festen Kontext ``inselhort-hostbind-v1``.

Ehrliche Grenze: Die Bindung ist eine Richtlinienprüfung, die neben den Daten
gespeichert wird, KEINE kryptografische Bindung. Wer das Plattenabbild UND die
Passphrase hat, kann die Schlüsseldatei ändern. Zweck ist, bei versehentlichem
oder beiläufigem Umzug den zweiten Faktor zu erzwingen und eine Spur
(``hostbind.log``) zu hinterlassen.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

CONTEXT = b"inselhort-hostbind-v1"
LOG_NAME = "hostbind.log"


def _machine_id() -> str:
    try:
        if sys.platform == "win32":
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
                0,
                winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
            ) as k:
                val = str(winreg.QueryValueEx(k, "MachineGuid")[0]).strip()
                if val:
                    return val
        elif sys.platform == "darwin":
            out = subprocess.run(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            ).stdout
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    val = line.split("=", 1)[1].strip().strip('"')
                    if val:
                        return val
        else:
            for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
                try:
                    val = Path(p).read_text(encoding="ascii").strip()
                except OSError:
                    continue
                if val:
                    return val
    except Exception:  # noqa: BLE001 - Fallback unten
        pass
    return _stored_id()


def _stored_id() -> str:
    """Zufällige, einmal gespeicherte ID, wenn das System keine Maschinen-ID hat.
    Ersetzt den MAC-Fallback: MAC-Adressen wechseln oft, und Container teilen sie."""
    from openjarvis.core.paths import get_config_dir

    path = get_config_dir() / "machine-id"
    try:
        val = path.read_text(encoding="ascii").strip()
    except OSError:
        val = ""
    if not val:
        val = uuid.uuid4().hex
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(val, encoding="ascii")
        except OSError:
            return f"mac:{uuid.getnode():012x}"  # nicht speicherbar: alter Notbehelf
    return f"rand:{val}"


def host_fingerprint() -> str:
    """SHA-256 (hex, 64 Zeichen) aus Maschinen-ID und festem Kontext."""
    return hashlib.sha256(CONTEXT + b"\x00" + _machine_id().encode("utf-8")).hexdigest()


def write_log(config_dir: Path, old_fp: str, new_fp: str) -> None:
    """Hängt eine JSON-Zeile (Zeit, Präfixe von altem/neuem Fingerabdruck) an."""
    config_dir.mkdir(parents=True, exist_ok=True)
    line = json.dumps(
        {"ts": time.time(), "old_fp_prefix": old_fp[:8], "new_fp_prefix": new_fp[:8]}
    )
    with open(config_dir / LOG_NAME, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
