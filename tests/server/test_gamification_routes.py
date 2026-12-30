"""Routen /v1/gamification: Abschalten, Probe-Lauf und Ergebnis-Speicherung."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from openjarvis.gamification import GamificationStore
from openjarvis.server.gamification_routes import router


class _PasskeyStub:
    enabled = False

    class store:  # noqa: N801
        @staticmethod
        def all() -> list:
            return []


def _client(tmp_path: Path) -> TestClient:
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    app.state.api_key = ""
    app.state.passkeys = None
    app.state.gamification = GamificationStore(tmp_path / "gamification.json")
    return TestClient(app)


def test_default_is_off_and_toggle_works(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/v1/gamification").json()["enabled"] is False
    assert (
        client.put("/v1/gamification/settings", json={"enabled": True}).json()[
            "enabled"
        ]
        is True
    )


def test_restore_probe_records_result(tmp_path: Path) -> None:
    client = _client(tmp_path)
    body = client.post("/v1/gamification/probes/restore").json()
    restore = next(m for m in body["missions"] if m["id"] == "restore")
    assert restore["passed"] is True
    assert restore["last_run"] is not None


def test_notfall_drill_records_result(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.app.state.passkeys = _PasskeyStub()  # type: ignore[attr-defined]
    body = client.post("/v1/gamification/drills/notfall").json()
    notfall = next(m for m in body["missions"] if m["id"] == "notfall")
    assert notfall["passed"] is True


def test_no_api_key_means_schluessel_open(tmp_path: Path) -> None:
    client = _client(tmp_path)
    body = client.get("/v1/gamification").json()
    assert (
        next(m for m in body["missions"] if m["id"] == "schluessel")["passed"] is False
    )
