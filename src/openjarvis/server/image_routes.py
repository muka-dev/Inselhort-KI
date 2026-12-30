"""OpenAI-style image endpoint. Off unless a backend is configured."""

from __future__ import annotations

import base64
import os
from typing import Callable, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from openjarvis.image.backend import (
    ImageBackend,
    ImageBackendError,
    ImageBackendUnavailable,
    ImageInvalidRequest,
    ImageTimeout,
)
from openjarvis.image.gpu import GpuBusy, GpuNotConfirmed
from openjarvis.image.safety import validate_request


class ImageRequest(BaseModel):
    prompt: str
    size: str = "1024x1024"
    n: int = 1
    seed: int = 0


def _as_response(images: list[bytes]) -> dict:
    return {
        "created": 0,
        "data": [
            {"b64_json": base64.b64encode(img).decode("ascii")} for img in images
        ],
    }


class GpuRequest(ImageRequest):
    confirm: bool = False


def make_gpu_router(get_gpu: Callable[[], object]) -> APIRouter:
    """On-demand GPU: quote first, then a confirmed job. Off unless configured."""
    router = APIRouter(prefix="/v1/images/gpu", tags=["images"])

    @router.get("/quote")
    def quote() -> dict:
        gpu = get_gpu()
        if gpu is None:
            raise HTTPException(503, "GPU-Abruf ist deaktiviert")
        return gpu.quote()

    @router.post("/generations")
    def generate(req: GpuRequest) -> dict:
        gpu = get_gpu()
        if gpu is None:
            raise HTTPException(503, "GPU-Abruf ist deaktiviert")
        try:
            images = gpu.generate(
                req.prompt, req.size, req.n, req.seed, confirm=req.confirm
            )
        except GpuNotConfirmed as exc:
            raise HTTPException(409, str(exc))
        except GpuBusy as exc:
            raise HTTPException(409, str(exc))
        except ImageInvalidRequest as exc:
            raise HTTPException(400, str(exc))
        except ImageBackendUnavailable as exc:
            raise HTTPException(503, f"GPU-Dienst nicht erreichbar: {exc}")
        except ImageTimeout as exc:
            raise HTTPException(504, str(exc))
        except ImageBackendError as exc:
            raise HTTPException(502, str(exc))
        return _as_response(images)

    return router


def make_image_router(
    get_backend: Callable[[], Optional[ImageBackend]],
) -> APIRouter:
    router = APIRouter(prefix="/v1/images", tags=["images"])

    @router.post("/generations")
    def generate(req: ImageRequest) -> dict:
        backend = get_backend()
        if backend is None:
            raise HTTPException(503, "Bildgenerierung ist deaktiviert")
        try:
            validate_request(req.prompt, req.size, req.n)
            images = backend.generate(req.prompt, req.size, req.n, req.seed)
        except ImageInvalidRequest as exc:
            raise HTTPException(400, str(exc))
        except ImageBackendUnavailable as exc:
            raise HTTPException(503, f"Bild-Dienst nicht erreichbar: {exc}")
        except ImageTimeout as exc:
            raise HTTPException(504, str(exc))
        except ImageBackendError as exc:
            raise HTTPException(502, str(exc))
        return _as_response(images)

    return router


def backend_from_env() -> Optional[ImageBackend]:
    """Off unless INSELHORT_IMAGE_ENABLED=1 and a local URL is set."""
    if os.environ.get("INSELHORT_IMAGE_ENABLED") != "1":
        return None
    from openjarvis.image.comfyui import ComfyUIBackend

    url = os.environ.get("INSELHORT_IMAGE_URL", "http://127.0.0.1:8188")
    return ComfyUIBackend(base_url=url)
