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


def test_scan_finds_complete_model_and_orphan_blobs(tmp_path):
    import hashlib

    blob = b"weights"
    d = hashlib.sha256(blob).hexdigest()
    (tmp_path / "blobs").mkdir()
    (tmp_path / "blobs" / f"sha256-{d}").write_bytes(blob)
    (tmp_path / "blobs" / ("sha256-" + "0" * 64)).write_bytes(b"abandoned")
    mdir = tmp_path / "manifests" / "registry.ollama.ai" / "library" / "qwen3.5"
    mdir.mkdir(parents=True)
    (mdir / "2b").write_text(
        json.dumps({"layers": [{"digest": f"sha256:{d}"}]})
    )
    res = wiz._scan_ollama_dir(tmp_path)
    assert res["models"] == [{"name": "qwen3.5:2b", "complete": True}]
    assert res["orphan_bytes"] == len(b"abandoned")


def test_local_dirs_prefer_env_and_dedupe(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path))
    monkeypatch.setattr(wiz.Path, "home", lambda: tmp_path)
    dirs = wiz._local_model_dirs()
    assert dirs == [tmp_path]


def test_installed_local_model_is_offered_without_download():
    opts = wiz.build_model_options(16.0, ["qwen3.5:2b"])
    hit = [o for o in opts if o["id"] == "qwen3.5:2b"]
    assert hit and hit[0]["installed"] is True
