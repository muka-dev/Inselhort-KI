"""Hortstand: Pegel, Insel und Abzeichen dürfen nur aus echten Prüfungen entstehen."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from openjarvis.gamification import (
    GamificationStore,
    build_status,
    run_notfall_drill,
    run_restore_probe,
)


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def _mission(status: dict, mid: str) -> dict:
    return next(m for m in status["missions"] if m["id"] == mid)


def test_nothing_green_without_tests() -> None:
    status = build_status({"passkey": True, "schluessel": True}, {}, enabled=True)
    assert status["pegel"] == 50
    assert _mission(status, "restore")["passed"] is False
    assert _mission(status, "notfall")["passed"] is False
    assert status["insel"][2] == {"id": "restore", "built": False}


def test_probe_expires_after_validity() -> None:
    fresh = build_status(
        {}, {"restore": {"ok": True, "at": _iso(1), "duration_ms": 5}}, True
    )
    stale = build_status(
        {}, {"restore": {"ok": True, "at": _iso(31), "duration_ms": 5}}, True
    )
    assert _mission(fresh, "restore")["passed"] is True
    assert _mission(stale, "restore")["passed"] is False


def test_failed_probe_does_not_count() -> None:
    status = build_status(
        {}, {"notfall": {"ok": False, "at": _iso(0), "duration_ms": 5}}, True
    )
    assert _mission(status, "notfall")["passed"] is False


def test_siegel_only_when_everything_passed() -> None:
    probes = {
        "restore": {"ok": True, "at": _iso(0), "duration_ms": 1},
        "notfall": {"ok": True, "at": _iso(0), "duration_ms": 1},
    }
    full = build_status({"passkey": True, "schluessel": True}, probes, True)
    partial = build_status({"passkey": True}, probes, True)
    siegel = lambda s: next(b for b in s["badges"] if b["id"] == "hortmeister")  # noqa: E731
    assert full["pegel"] == 100 and siegel(full)["earned"] is True
    assert siegel(partial)["earned"] is False


def test_store_roundtrip_and_default_off(tmp_path: Path) -> None:
    store = GamificationStore(tmp_path / "gamification.json")
    assert store.enabled() is False
    store.set_enabled(True)
    assert store.enabled() is True
    entry = store.record_probe("restore", True, 12)
    assert store.probes()["restore"] == entry


def test_restore_probe_really_roundtrips(tmp_path: Path) -> None:
    result = run_restore_probe(workdir=tmp_path)
    assert result["ok"] is True
    assert result["duration_ms"] >= 0


def test_notfall_drill_passes_on_writable_dir(tmp_path: Path) -> None:
    assert run_notfall_drill(tmp_path, lambda: True)["ok"] is True


def test_notfall_drill_fails_when_check_raises(tmp_path: Path) -> None:
    def boom() -> bool:
        raise RuntimeError("kaputt")

    assert run_notfall_drill(tmp_path, boom)["ok"] is False


def test_notfall_drill_fails_on_missing_dir(tmp_path: Path) -> None:
    assert run_notfall_drill(tmp_path / "fehlt", lambda: True)["ok"] is False
