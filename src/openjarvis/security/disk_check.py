"""Plattenverschlüsselung prüfen (Ebene 1: BitLocker / LUKS / FileVault).

``disk_encrypted()`` liefert True/False oder ``None`` (nicht feststellbar).
Grenze: geprüft wird nur das Systemlaufwerk bzw. die Wurzel-Kette (Linux);
zusätzliche Datenlaufwerke werden nicht betrachtet.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Callable

Runner = Callable[[list[str]], str]

_ON = ("schutz aktiviert", "protection on")
_OFF = ("schutz deaktiviert", "protection off")


def _default_runner(cmd: list[str]) -> str:
    res = subprocess.run(  # noqa: S603
        cmd,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=20,
        check=False,
    )
    if res.returncode != 0:
        raise OSError(res.stderr.strip() or res.stdout.strip() or "Fehler")
    return res.stdout


def _windows(run: Runner) -> bool | None:
    drive = os.environ.get("SystemDrive", "C:")
    try:
        out = run(["manage-bde", "-status", drive]).lower()
        if any(t in out for t in _ON):
            return True
        if any(t in out for t in _OFF):
            return False
    except Exception:  # noqa: BLE001 - z. B. Zugriff verweigert (kein Admin)
        pass
    try:
        out = (
            run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"(Get-BitLockerVolume -MountPoint {drive}).ProtectionStatus",
                ]
            )
            .strip()
            .lower()
        )
    except Exception:  # noqa: BLE001
        return None
    if out in ("on", "1"):
        return True
    if out in ("off", "0"):
        return False
    return None


def _linux(run: Runner) -> bool | None:
    try:
        source = run(["findmnt", "-n", "-o", "SOURCE", "/"]).strip().splitlines()
        if not source:
            return None
        # -s: Vorfahren-Kette des Wurzelgeräts (nur diese zählt).
        types = run(["lsblk", "-s", "-n", "-o", "TYPE", source[0].strip()])
    except Exception:  # noqa: BLE001
        return None
    return "crypt" in types.split()


def _macos(run: Runner) -> bool | None:
    try:
        out = run(["fdesetup", "status"]).lower()
    except Exception:  # noqa: BLE001
        return None
    if "filevault is on" in out:
        return True
    if "filevault is off" in out:
        return False
    return None


def disk_encrypted(
    platform: str | None = None, runner: Runner | None = None
) -> bool | None:
    """True/False, ob das Systemlaufwerk verschlüsselt ist; None = unbekannt."""
    plat = platform or sys.platform
    run = runner or _default_runner
    if plat.startswith("win"):
        return _windows(run)
    if plat.startswith("linux"):
        return _linux(run)
    if plat == "darwin":
        return _macos(run)
    return None


def status_text(result: bool | None) -> str:
    if result is True:
        return "aktiv"
    if result is False:
        return "inaktiv"
    return "nicht feststellbar"


def enforce(
    result: bool | None, require: bool, *, allow_unknown: bool = False
) -> str | None:
    """Bewertet das Prüfergebnis für den Serverstart.

    Mit ``require`` startet der Server nur bei nachgewiesener Verschlüsselung:
    ``SystemExit(1)`` bei unverschlüsselter Platte und auch, wenn sich der Zustand
    nicht feststellen lässt (außer ``allow_unknown``). Sonst: Warntext oder None.
    """
    if result is False:
        if require:
            sys.stderr.write(
                "Abbruch: Die Systemplatte ist nicht verschlüsselt, "
                "[security] require_disk_encryption ist aber aktiviert. "
                "Bitte BitLocker/LUKS/FileVault einschalten.\n"
            )
            raise SystemExit(1)
        return (
            "Warnung: Die Systemplatte ist nicht verschlüsselt. "
            "Bei Diebstahl sind die Daten lesbar."
        )
    if result is None:
        if require and not allow_unknown:
            sys.stderr.write(
                "Abbruch: Die Plattenverschlüsselung ist nicht feststellbar, "
                "[security] require_disk_encryption ist aber aktiviert. Meist "
                "fehlen Administratorrechte. Entweder den Server mit diesen "
                "Rechten starten oder die Verschlüsselung selbst prüfen und dann "
                "[security] allow_unknown_disk_encryption = true setzen.\n"
            )
            raise SystemExit(1)
        return (
            "Warnung: Plattenverschlüsselung nicht feststellbar "
            "(z. B. fehlende Administratorrechte)."
        )
    return None
