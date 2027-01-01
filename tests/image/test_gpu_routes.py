"""POST /v1/images/gpu/generations: confirm gate, busy and error mapping."""

import base64

from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.image.backend import ImageBackendUnavailable
from openjarvis.image.gpu import GpuBusy
from openjarvis.server.image_routes import make_gpu_router

PNG = b"\x89PNG\r\n\x1a\n" + b"data"


class _Gpu:
    def __init__(self, error=None):
        self.error = error
        self.confirmed = None

    def quote(self):
        return {"max_eur": 1.5, "max_minutes": 10}

    def generate(self, prompt, size, n, seed, *, confirm):
        self.confirmed = confirm
        if self.error:
            raise self.error
        if not confirm:
            from openjarvis.image.gpu import GpuNotConfirmed

            raise GpuNotConfirmed("Bitte Kosten bestätigen")
        return [PNG] * n


def _client(gpu) -> TestClient:
    app = FastAPI()
    app.include_router(make_gpu_router(lambda: gpu))
    return TestClient(app)


def test_quote_is_shown_before_any_job() -> None:
    resp = _client(_Gpu()).get("/v1/images/gpu/quote")
    assert resp.status_code == 200
    assert resp.json()["max_eur"] == 1.5


def test_disabled_gpu_returns_503() -> None:
    app = FastAPI()
    app.include_router(make_gpu_router(lambda: None))
    resp = TestClient(app).post("/v1/images/gpu/generations", json={"prompt": "x"})
    assert resp.status_code == 503


def test_missing_confirm_returns_409() -> None:
    resp = _client(_Gpu()).post("/v1/images/gpu/generations", json={"prompt": "x"})
    assert resp.status_code == 409


def test_confirmed_job_returns_base64_png() -> None:
    resp = _client(_Gpu()).post(
        "/v1/images/gpu/generations", json={"prompt": "x", "confirm": True}
    )
    assert resp.status_code == 200
    assert base64.b64decode(resp.json()["data"][0]["b64_json"]) == PNG


def test_busy_returns_409_and_unreachable_503() -> None:
    assert (
        _client(_Gpu(GpuBusy("läuft")))
        .post("/v1/images/gpu/generations", json={"prompt": "x", "confirm": True})
        .status_code
        == 409
    )
    assert (
        _client(_Gpu(ImageBackendUnavailable("x")))
        .post("/v1/images/gpu/generations", json={"prompt": "x", "confirm": True})
        .status_code
        == 503
    )
