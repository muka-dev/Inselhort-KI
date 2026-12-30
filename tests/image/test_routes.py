"""POST /v1/images/generations: switch, status codes and response shape."""

import base64

from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.image.backend import ImageBackendUnavailable
from openjarvis.server.image_routes import make_image_router

PNG = b"\x89PNG\r\n\x1a\n" + b"data"


class _Fake:
    def generate(self, prompt, size, n, seed):
        return [PNG] * n


class _Down:
    def generate(self, prompt, size, n, seed):
        raise ImageBackendUnavailable("refused")


def _client(backend) -> TestClient:
    app = FastAPI()
    app.include_router(make_image_router(lambda: backend))
    return TestClient(app)


def test_disabled_returns_503_with_reason() -> None:
    resp = _client(None).post(
        "/v1/images/generations", json={"prompt": "Leuchtturm"}
    )
    assert resp.status_code == 503
    assert "deaktiviert" in resp.json()["detail"]


def test_success_returns_base64_png() -> None:
    resp = _client(_Fake()).post(
        "/v1/images/generations",
        json={"prompt": "Leuchtturm", "size": "512x512", "n": 1},
    )
    assert resp.status_code == 200
    item = resp.json()["data"][0]
    assert base64.b64decode(item["b64_json"]) == PNG


def test_unreachable_backend_returns_503() -> None:
    resp = _client(_Down()).post(
        "/v1/images/generations", json={"prompt": "x"}
    )
    assert resp.status_code == 503


def test_invalid_size_returns_400() -> None:
    resp = _client(_Fake()).post(
        "/v1/images/generations", json={"prompt": "x", "size": "4096x4096"}
    )
    assert resp.status_code == 400
