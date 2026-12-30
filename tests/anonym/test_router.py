"""HTTP-Route /v1/anonymize: anonymisieren, zurückübersetzen, löschen."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.anonym.router import create_anonym_router

MAIL = "max@example-kanzlei.de"


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    app = FastAPI()
    app.include_router(create_anonym_router(data_dir=tmp_path, key=b"k" * 32))
    return TestClient(app)


def test_anonymize_hides_mail_and_returns_id(client: TestClient) -> None:
    r = client.post("/v1/anonymize", json={"text": f"Schreib an {MAIL}", "terms": []})
    assert r.status_code == 200
    body = r.json()
    assert MAIL not in body["text"]
    assert body["counts"] == {"E-MAIL": 1}
    assert body["review_required"] is True
    assert body["id"]


def test_restore_with_id(client: TestClient) -> None:
    body = {"text": f"Mail {MAIL}", "terms": []}
    job = client.post("/v1/anonymize", json=body).json()
    r = client.post(f"/v1/anonymize/{job['id']}/restore", json={"text": job["text"]})
    assert r.status_code == 200
    assert r.json()["text"] == f"Mail {MAIL}"


def test_restore_unknown_id_is_404(client: TestClient) -> None:
    r = client.post("/v1/anonymize/gibt-es-nicht/restore", json={"text": "x"})
    assert r.status_code == 404


def test_delete_removes_mapping(client: TestClient) -> None:
    job = client.post("/v1/anonymize", json={"text": MAIL, "terms": []}).json()
    assert client.delete(f"/v1/anonymize/{job['id']}").status_code == 200
    r = client.post(f"/v1/anonymize/{job['id']}/restore", json={"text": job["text"]})
    assert r.status_code == 404
