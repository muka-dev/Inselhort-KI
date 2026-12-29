"""inselhort: Endpunkte für den visuellen Einrichtungsassistenten (/setup).

Replaces ``ih init`` for customers: hardware check, model choice and download,
memory choice, finish. All error texts are customer-friendly, no
developer messages.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from openjarvis.core.config import (
    _MODEL_TIERS,
    DEFAULT_CONFIG_DIR,
    DEFAULT_CONFIG_PATH,
    _available_memory_gb,
    detect_hardware,
    estimated_download_gb,
)
from openjarvis.server.storage_check import storage_status

router = APIRouter(prefix="/v1/setup", tags=["setup-wizard"])

DONE_MARKER = DEFAULT_CONFIG_DIR / "inselhort-setup-done"

# Mistral als EU-Option neben Qwen: (max. nutzbarer Speicher in GB, Modell, Größe GB)
_MISTRAL_TIERS = [(8.0, "ministral-3:3b", 3.0), (10_000.0, "ministral-3:8b", 6.0)]

_FRIENDLY = {
    "offline": (
        "The model library cannot be reached right now. "
        "Please check the internet connection and try again."
    ),
    "notfound": "This model was not found. Please choose another one.",
    "disk": "There is not enough free storage on this box.",
    "generic": ("The download was interrupted. It will resume on the next attempt."),
}


def _hardware_payload() -> Dict[str, Any]:
    hw = detect_hardware()
    avail = _available_memory_gb(hw)
    try:
        free_gb = shutil.disk_usage(DEFAULT_CONFIG_DIR.parent).free / 1e9
    except OSError:
        free_gb = 0.0
    gpu = hw.gpu
    ram_ok = hw.ram_gb >= 8
    disk_ok = free_gb >= 10
    return {
        "cpu": hw.cpu_brand or "Unknown processor",
        "cores": hw.cpu_count,
        "ram_gb": round(hw.ram_gb, 1),
        "gpu": (gpu.name if gpu and gpu.name else None),
        "gpu_vram_gb": (round(gpu.vram_gb, 1) if gpu else 0),
        "free_disk_gb": round(free_gb, 1),
        "usable_model_gb": round(max(avail, 0.0), 1),
        "checks": [
            {"key": "ram", "ok": ram_ok, "label": "Memory"},
            {"key": "disk", "ok": disk_ok, "label": "Storage"},
        ],
        "status": "ok" if ram_ok and disk_ok else "limited",
    }


def build_model_options(
    usable_gb: float, installed: List[str] | None = None
) -> List[Dict[str, Any]]:
    """Modellkarten passend zur Hardware: Qwen (empfohlen) und Mistral (EU)."""
    installed = installed or []
    qwen = "qwen3.5:27b"
    for max_ram, model_id in _MODEL_TIERS:
        if usable_gb <= max_ram:
            qwen = model_id
            break
    mistral, m_size = next(
        ((m, s) for limit, m, s in _MISTRAL_TIERS if usable_gb <= limit),
        (_MISTRAL_TIERS[-1][1], _MISTRAL_TIERS[-1][2]),
    )
    m = re.search(r"(\d+(?:\.\d+)?)b$", qwen)
    q_size = round(estimated_download_gb(float(m.group(1))), 1) if m else 5.0
    options = [
        {
            "id": qwen,
            "family": "Qwen",
            "origin": "Alibaba, open license",
            "recommended": True,
            "size_gb": q_size,
            "desc": "Strong all-rounder, very good with documents and German.",
        },
        {
            "id": mistral,
            "family": "Mistral",
            "origin": "Mistral AI, France (EU)",
            "recommended": False,
            "size_gb": m_size,
            "desc": "European alternative, lean and fast.",
        },
    ]
    # Bereits lokal installierte Qwen-/Mistral-Modelle anbieten,
    # damit kein Download nötig ist.
    listed = {o["id"] for o in options}
    for name in installed:
        low = name.lower()
        if name in listed or not any(k in low for k in ("qwen", "mistral")):
            continue
        if "embed" in low:
            continue
        options.append(
            {
                "id": name,
                "family": "Qwen" if "qwen" in low else "Mistral",
                "origin": "Already on this box",
                "recommended": False,
                "size_gb": 0.0,
                "desc": "Already on this box. No download needed.",
            }
        )
    for o in options:
        o["fits"] = o["size_gb"] * 1.3 <= max(usable_gb, 0.1) or usable_gb == 0
        o["installed"] = o["id"] in installed
        o["minutes"] = max(1, round(o["size_gb"] * 1.6))  # grob bei 100 Mbit/s
    return options


def _set_toml_key(text: str, section: str, key: str, value: str) -> str:
    """Setzt ``key = "value"`` in ``[section]`` und lässt alles andere unberührt."""
    line = f'{key} = "{value}"'
    sec = re.compile(rf"^\[{re.escape(section)}\]\s*$", re.M)
    m = sec.search(text)
    if not m:
        return text.rstrip("\n") + f"\n\n[{section}]\n{line}\n"
    nxt = re.compile(r"^\[", re.M).search(text, m.end())
    end = nxt.start() if nxt else len(text)
    body = text[m.end() : end]
    key_re = re.compile(rf"^{re.escape(key)}\s*=.*$", re.M)
    if key_re.search(body):
        body = key_re.sub(line, body, count=1)
    else:
        body = "\n" + line + body
    return text[: m.end()] + body + text[end:]


def _ollama_host(request: Request) -> str:
    from openjarvis.server.routes import _find_ollama_engine

    engine = getattr(request.app.state, "engine", None)
    ollama = _find_ollama_engine(engine) if engine is not None else None
    return getattr(ollama or engine, "_host", None) or "http://localhost:11434"


def _scan_ollama_dir(models_dir: Path) -> Dict[str, Any]:
    """Liest Ollama-Manifeste: vollständige Modelle und verwaiste Blobs."""
    import os

    manifests = models_dir / "manifests"
    blobs = models_dir / "blobs"
    models: List[Dict[str, Any]] = []
    referenced: set = set()
    if not manifests.is_dir():
        return {"dir": str(models_dir), "models": [], "orphan_bytes": 0}
    for mf in manifests.rglob("*"):
        if not mf.is_file():
            continue
        parts = mf.relative_to(manifests).parts  # host/namespace/name/tag
        if len(parts) < 3:
            continue
        ns, name, tag = parts[-3], parts[-2], parts[-1]
        model = f"{name}:{tag}" if ns == "library" else f"{ns}/{name}:{tag}"
        try:
            layers = json.loads(mf.read_text(encoding="utf-8")).get("layers", [])
        except (OSError, ValueError):
            continue
        digests = [
            layer["digest"].replace(":", "-")
            for layer in layers
            if isinstance(layer, dict) and "digest" in layer
        ]
        referenced.update(digests)
        complete = bool(digests) and all((blobs / d).is_file() for d in digests)
        models.append({"name": model, "complete": complete})
    orphan = 0
    if blobs.is_dir():
        for b in blobs.iterdir():
            if b.is_file() and b.name not in referenced:
                orphan += os.path.getsize(b)
    return {"dir": str(models_dir), "models": models, "orphan_bytes": orphan}


def _local_model_dirs() -> List[Path]:
    """Bekannte Ollama-Modellordner, ohne Doppelungen."""
    import os

    cands = [
        os.environ.get("OLLAMA_MODELS", ""),
        str(Path.home() / ".ollama" / "models"),
        str(Path.home() / ".openjarvis" / "models"),
    ]
    seen: List[Path] = []
    for c in cands:
        if not c:
            continue
        p = Path(c).expanduser()
        if p.is_dir() and p not in seen:
            seen.append(p)
    return seen


def scan_local_models() -> List[Dict[str, Any]]:
    return [_scan_ollama_dir(d) for d in _local_model_dirs()]


def _inference_setup_done() -> bool:
    """Erledigt, wenn die Desktop-Startkonfiguration ein bestätigtes Modell enthält.

    ``inference.json`` ist die Quelle der Wahrheit für den Desktop-Start (lib.rs);
    der Marker allein greift nicht, wenn der Assistent vor dem letzten Klick abbricht.
    """
    path = Path.home() / ".openjarvis" / "inference.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (
        cfg.get("kind") == "ollama"
        and cfg.get("confirmed") is True
        and bool(cfg.get("model"))
    )


@router.get("/state")
async def setup_state() -> Dict[str, Any]:
    return {"completed": DONE_MARKER.exists() or _inference_setup_done()}


@router.get("/hardware")
async def setup_hardware() -> Dict[str, Any]:
    return _hardware_payload()


@router.get("/storage")
async def setup_storage() -> Dict[str, Any]:
    """Nur lesend: Status der LUKS-Verschlüsselung des Datenträgers."""
    return storage_status()


@router.get("/models")
async def setup_models(request: Request) -> Dict[str, Any]:
    import httpx

    hw = _hardware_payload()
    installed: List[str] = []
    try:
        async with httpx.AsyncClient(base_url=_ollama_host(request), timeout=3.0) as c:
            r = await c.get("/api/tags")
            installed = [x.get("name", "") for x in r.json().get("models", [])]
    except Exception:
        pass
    return {
        "options": build_model_options(hw["usable_model_gb"], installed),
        "local": scan_local_models(),
    }


@router.post("/pull")
async def setup_pull(request: Request) -> StreamingResponse:
    """Lädt ein Modell über Ollama, Fortschritt als Server-Sent Events."""
    import httpx

    body = await request.json()
    model = str(body.get("model", "")).strip()
    if not model or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", model):
        raise HTTPException(status_code=400, detail="Invalid model selection.")
    if body.get("confirmed") is not True:
        raise HTTPException(status_code=403, detail="Download not confirmed.")
    from openjarvis.security.egress import model_pull_refusal

    refusal = model_pull_refusal(model)
    if refusal:
        raise HTTPException(status_code=403, detail=refusal)
    host = _ollama_host(request)

    async def events() -> AsyncIterator[str]:
        def ev(**kw: Any) -> str:
            return f"data: {json.dumps(kw)}\n\n"

        try:
            async with httpx.AsyncClient(base_url=host, timeout=None) as c:
                async with c.stream(
                    "POST", "/api/pull", json={"name": model, "stream": True}
                ) as r:
                    if r.status_code == 404:
                        yield ev(error=_FRIENDLY["notfound"])
                        return
                    if r.status_code >= 400:
                        yield ev(error=_FRIENDLY["generic"])
                        return
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            d = json.loads(line)
                        except ValueError:
                            continue
                        if "error" in d:
                            msg = str(d["error"]).lower()
                            key = (
                                "disk"
                                if "space" in msg
                                else "notfound"
                                if "not found" in msg or "manifest" in msg
                                else "offline"
                                if "dial" in msg or "lookup" in msg or "timeout" in msg
                                else "generic"
                            )
                            yield ev(error=_FRIENDLY[key])
                            return
                        total, done = d.get("total"), d.get("completed")
                        if total:
                            yield ev(
                                pct=int((done or 0) / total * 100),
                                done_gb=round((done or 0) / 1e9, 2),
                                total_gb=round(total / 1e9, 2),
                                status="download",
                            )
                        elif d.get("status") == "success":
                            yield ev(pct=100, status="done")
                        else:
                            yield ev(status="prepare")
        except (httpx.ConnectError, httpx.ConnectTimeout):
            yield ev(error=_FRIENDLY["offline"])
        except httpx.HTTPError:
            yield ev(error=_FRIENDLY["generic"])

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/finish")
async def setup_finish(request: Request) -> Dict[str, Any]:
    """Schreibt Modell und Speicher in die Konfiguration, markiert Abschluss."""
    body = await request.json()
    model = str(body.get("model", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9._:/-]{0,80}", model):
        raise HTTPException(status_code=400, detail="Invalid model selection.")
    path = Path(DEFAULT_CONFIG_PATH)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if model:
        text = _set_toml_key(text, "intelligence", "default_model", model)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    DONE_MARKER.write_text("ok\n", encoding="utf-8")
    return {"status": "ok"}


__all__ = ["router"]
