"""ComfyUI adapter: sends a Qwen-Image workflow and fetches the PNG."""

from __future__ import annotations

import copy
import json
import time
from importlib import resources
from typing import Any

import httpx

from openjarvis.image.backend import (
    ImageBackendError,
    ImageBackendUnavailable,
    ImageTimeout,
)
from openjarvis.image.safety import validate_base_url, validate_request

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _load_template() -> dict[str, Any]:
    text = (
        resources.files("openjarvis.image.workflows")
        .joinpath("qwen_image.json")
        .read_text(encoding="utf-8")
    )
    return json.loads(text)


def build_workflow(prompt: str, width: int, height: int, seed: int) -> dict:
    values = {
        "{{PROMPT}}": prompt,
        "{{WIDTH}}": width,
        "{{HEIGHT}}": height,
        "{{SEED}}": seed,
    }

    def fill(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: fill(v) for k, v in node.items()}
        if isinstance(node, list):
            return [fill(v) for v in node]
        if isinstance(node, str) and node in values:
            return values[node]
        return node

    return fill(copy.deepcopy(_load_template()))


class ComfyUIBackend:
    def __init__(
        self,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
        poll_interval_s: float = 1.0,
        timeout_s: float = 300.0,
    ) -> None:
        self._client = httpx.Client(
            base_url=validate_base_url(base_url),
            transport=transport,
            timeout=10.0,
        )
        self._poll = poll_interval_s
        self._timeout = timeout_s

    def generate(self, prompt: str, size: str, n: int, seed: int) -> list[bytes]:
        validate_request(prompt=prompt, size=size, n=n)
        width, height = (int(v) for v in size.split("x"))
        images: list[bytes] = []
        for i in range(n):
            graph = build_workflow(prompt, width, height, seed + i)
            images.append(self._run(graph))
        return images

    def _run(self, graph: dict) -> bytes:
        try:
            posted = self._client.post("/prompt", json={"prompt": graph})
            posted.raise_for_status()
            prompt_id = posted.json()["prompt_id"]
        except httpx.TransportError as exc:
            raise ImageBackendUnavailable(str(exc)) from exc
        except (httpx.HTTPStatusError, KeyError, ValueError) as exc:
            raise ImageBackendError(f"ComfyUI lehnt Workflow ab: {exc}") from exc

        deadline = time.monotonic() + self._timeout
        while True:
            if time.monotonic() >= deadline:
                raise ImageTimeout(f"Bildjob {prompt_id} nach {self._timeout}s")
            try:
                hist = self._client.get(f"/history/{prompt_id}").json()
            except httpx.TransportError as exc:
                raise ImageBackendUnavailable(str(exc)) from exc
            if prompt_id in hist:
                return self._fetch_first_image(hist[prompt_id])
            time.sleep(self._poll)

    def _fetch_first_image(self, job: dict) -> bytes:
        for out in job.get("outputs", {}).values():
            for img in out.get("images", []):
                try:
                    resp = self._client.get(
                        "/view",
                        params={
                            "filename": img["filename"],
                            "subfolder": img.get("subfolder", ""),
                            "type": img.get("type", "output"),
                        },
                    )
                    resp.raise_for_status()
                except httpx.HTTPError as exc:
                    raise ImageBackendError(str(exc)) from exc
                if resp.content[:8] != _PNG_MAGIC:
                    raise ImageBackendError("Ausgabe ist kein PNG")
                return resp.content
        raise ImageBackendError("Job ohne Bildausgabe")
