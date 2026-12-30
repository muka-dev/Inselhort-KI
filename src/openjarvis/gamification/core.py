"""Missionen, Pegel, Abzeichen und die beiden lokalen Selbstprüfungen."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tarfile
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

RESTORE_VALID_DAYS = 30
DRILL_VALID_DAYS = 90


@dataclass(frozen=True)
class Mission:
    id: str
    title: str
    hint: str
    valid_days: Optional[int] = None  # None = Zustand, kein Test


MISSIONS: List[Mission] = [
    Mission(
        "passkey",
        "Passkey-Anmeldung einrichten",
        "Einstellungen → Passkeys → Gerät hinzufügen.",
    ),
    Mission(
        "schluessel",
        "API-Schlüssel setzen",
        "Einstellungen → Zugang → Schlüssel erzeugen.",
    ),
    Mission(
        "restore",
        "Wiederherstellung testen",
        "Probe-Restore starten. Er prüft im Testverzeichnis das Backup-Format.",
        RESTORE_VALID_DAYS,
    ),
    Mission(
        "notfall",
        "Notfall-Übung bestehen",
        "Übung starten. Sie prüft Speicher, Konfiguration und Anmeldung ohne Internet.",
        DRILL_VALID_DAYS,
    ),
]

BADGES = {
    "passkey": "Passkey aktiv",
    "restore": "Erster Restore",
    "notfall": "Notfall bestanden",
}
SIEGEL_ID = "hortmeister"


class GamificationStore:
    """Kleine JSON-Datei neben der Konfiguration. Nur Ergebnisse, keine Daten."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _load(self) -> Dict[str, Any]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"enabled": False, "probes": {}}

    def _save(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def enabled(self) -> bool:
        return bool(self._load().get("enabled", False))

    def set_enabled(self, value: bool) -> None:
        data = self._load()
        data["enabled"] = bool(value)
        self._save(data)

    def probes(self) -> Dict[str, Any]:
        return dict(self._load().get("probes", {}))

    def record_probe(self, key: str, ok: bool, duration_ms: int) -> Dict[str, Any]:
        data = self._load()
        entry = {
            "ok": bool(ok),
            "at": _now().isoformat(),
            "duration_ms": int(duration_ms),
        }
        data.setdefault("probes", {})[key] = entry
        self._save(data)
        return entry


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _probe_is_valid(entry: Optional[Dict[str, Any]], valid_days: int) -> bool:
    if not entry or not entry.get("ok"):
        return False
    try:
        at = datetime.fromisoformat(entry["at"])
    except (KeyError, ValueError):
        return False
    return _now() - at <= timedelta(days=valid_days)


def build_status(
    facts: Dict[str, bool], probes: Dict[str, Any], enabled: bool
) -> Dict[str, Any]:
    """Pegel, Insel und Abzeichen aus echten Fakten und gespeicherten Testergebnissen.

    ``facts`` kommt aus dem Systemzustand (z. B. Passkeys vorhanden). Ein
    Test zählt nur mit gültigem, erfolgreichem Lauf. Fehlt er, bleibt die
    Mission offen, nie grün ohne Test.
    """
    missions = []
    for m in MISSIONS:
        if m.valid_days is None:
            passed = bool(facts.get(m.id, False))
            last = None
        else:
            entry = probes.get(m.id)
            passed = _probe_is_valid(entry, m.valid_days)
            last = entry.get("at") if entry else None
        missions.append(
            {
                "id": m.id,
                "title": m.title,
                "hint": m.hint,
                "passed": passed,
                "last_run": last,
            }
        )

    passed_count = sum(1 for m in missions if m["passed"])
    total = len(missions)
    pegel = round(100 * passed_count / total) if total else 0
    passed_ids = {m["id"] for m in missions if m["passed"]}

    badges = [
        {"id": bid, "title": title, "earned": bid in passed_ids}
        for bid, title in BADGES.items()
    ]
    badges.append(
        {
            "id": SIEGEL_ID,
            "title": "Hortmeister-Siegel (Selbstprüfung)",
            "earned": passed_count == total,
        }
    )
    return {
        "enabled": enabled,
        "pegel": pegel,
        "missions": missions,
        # Ein Gebäude pro Mission: die Insel wächst mit jeder belegten Schutzstufe.
        "insel": [{"id": m["id"], "built": m["passed"]} for m in missions],
        "badges": badges,
        "note": "Nur belegte Prüfungen zählen. Keine Daten verlassen diese Box.",
    }


def run_restore_probe(workdir: Optional[Path] = None) -> Dict[str, Any]:
    """Packt Testdaten in ein Archiv, entpackt sie woanders und vergleicht Hashes."""
    started = time.monotonic()
    payload = secrets.token_bytes(64 * 1024)
    expected = hashlib.sha256(payload).hexdigest()
    ok = False
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        base = Path(tmp)
        src = base / "src"
        dst = base / "restore"
        src.mkdir()
        dst.mkdir()
        (src / "probe.bin").write_bytes(payload)
        archive = base / "backup.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(src / "probe.bin", arcname="probe.bin")
        with tarfile.open(archive, "r:gz") as tar:
            extracted = tar.extractfile("probe.bin")
            if extracted is not None:
                (dst / "probe.bin").write_bytes(extracted.read())
        ok = hashlib.sha256((dst / "probe.bin").read_bytes()).hexdigest() == expected
    return {"ok": ok, "duration_ms": int((time.monotonic() - started) * 1000)}


def run_notfall_drill(
    config_dir: Path,
    passkey_ready: Callable[[], bool],
) -> Dict[str, Any]:
    """Zeitgemessene Bereitschaftsprüfung: Schreibzugriff, Konfiguration, Anmeldung."""
    started = time.monotonic()
    checks: List[bool] = []
    probe_file = config_dir / f".drill-{secrets.token_hex(4)}"
    try:
        probe_file.write_text("ok", encoding="utf-8")
        checks.append(probe_file.read_text(encoding="utf-8") == "ok")
    except OSError:
        checks.append(False)
    finally:
        try:
            probe_file.unlink()
        except OSError:
            pass
    checks.append(config_dir.is_dir())
    try:
        checks.append(bool(passkey_ready()))
    except Exception:  # noqa: BLE001 - jede Störung zählt als nicht bestanden
        checks.append(False)
    return {"ok": all(checks), "duration_ms": int((time.monotonic() - started) * 1000)}
