"""Beta-Sperre: Downloads nur mit Freigabe, Modelle nicht löschbar, Setup-Status aus inference.json."""

import asyncio
import json

import pytest
from fastapi import HTTPException

from openjarvis.server import setup_wizard_routes as wiz
from openjarvis.server.routes import delete_model


def test_delete_model_is_blocked():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(delete_model("qwen3.5:2b", request=None))
    assert exc.value.status_code == 403


def test_setup_done_from_confirmed_inference_config(tmp_path, monkeypatch):
    monkeypatch.setattr(wiz.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(wiz, "DONE_MARKER", tmp_path / "missing-marker")
    cfg_dir = tmp_path / ".openjarvis"
    cfg_dir.mkdir()
    (cfg_dir / "inference.json").write_text(
        json.dumps({"kind": "ollama", "confirmed": True, "model": "qwen3.5:2b"})
    )
    assert wiz._inference_setup_done() is True


def test_setup_not_done_without_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(wiz.Path, "home", lambda: tmp_path)
    cfg_dir = tmp_path / ".openjarvis"
    cfg_dir.mkdir()
    (cfg_dir / "inference.json").write_text(
        json.dumps({"kind": "ollama", "confirmed": False, "model": "qwen3.5:2b"})
    )
    assert wiz._inference_setup_done() is False


def test_setup_pull_requires_confirmation():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(wiz.router)
    r = TestClient(app).post("/v1/setup/pull", json={"model": "qwen3.5:4b"})
    assert r.status_code == 403
