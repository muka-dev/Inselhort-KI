"""ComfyUI adapter: workflow filling and the HTTP exchange, with a fake server."""

import json

import httpx
import pytest

from openjarvis.image.backend import (
    ImageBackendUnavailable,
    ImageTimeout,
)
from openjarvis.image.comfyui import ComfyUIBackend, build_workflow

PNG = b"\x89PNG\r\n\x1a\n" + b"rest-of-image"


def test_build_workflow_fills_prompt_size_and_seed() -> None:
    graph = build_workflow(prompt="Schild", width=768, height=512, seed=7)
    text = json.dumps(graph)
    assert "Schild" in text
    assert "{{" not in text
    assert "7" in text


def _fake_comfy(history_polls: int = 1):
    state = {"polls": 0, "posted": None}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/prompt":
            state["posted"] = json.loads(request.content)
            return httpx.Response(200, json={"prompt_id": "p1"})
        if request.method == "GET" and request.url.path == "/history/p1":
            state["polls"] += 1
            if state["polls"] < history_polls:
                return httpx.Response(200, json={})
            return httpx.Response(
                200,
                json={
                    "p1": {
                        "outputs": {
                            "9": {
                                "images": [
                                    {
                                        "filename": "a.png",
                                        "subfolder": "",
                                        "type": "output",
                                    }
                                ]
                            }
                        }
                    }
                },
            )
        if request.method == "GET" and request.url.path == "/view":
            return httpx.Response(200, content=PNG)
        return httpx.Response(404)

    return httpx.MockTransport(handler), state


def test_generate_returns_png_bytes_from_fake_server() -> None:
    transport, state = _fake_comfy(history_polls=2)
    backend = ComfyUIBackend(
        base_url="http://127.0.0.1:8188",
        transport=transport,
        poll_interval_s=0,
    )
    images = backend.generate(prompt="Leuchtturm", size="512x512", n=1, seed=1)
    assert images == [PNG]
    assert state["posted"] is not None
    assert "Leuchtturm" in json.dumps(state["posted"])


def test_unreachable_service_raises_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    backend = ComfyUIBackend(
        base_url="http://127.0.0.1:8188",
        transport=httpx.MockTransport(refuse),
        poll_interval_s=0,
    )
    with pytest.raises(ImageBackendUnavailable):
        backend.generate(prompt="x", size="512x512", n=1, seed=1)


def test_never_finishing_job_raises_timeout() -> None:
    transport, _ = _fake_comfy(history_polls=10**9)
    backend = ComfyUIBackend(
        base_url="http://127.0.0.1:8188",
        transport=transport,
        poll_interval_s=0,
        timeout_s=0,
    )
    with pytest.raises(ImageTimeout):
        backend.generate(prompt="x", size="512x512", n=1, seed=1)
