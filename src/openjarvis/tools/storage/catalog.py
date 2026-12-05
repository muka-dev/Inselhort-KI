# ruff: noqa: E501  (UI-Texte)
"""Catalog of selectable memory backends, for the setup UI and the API.

Lists every backend a customer can pick, whether its package is installed,
which options it takes, and persists the choice under the config directory
(``memory_backend.json``) so it survives restarts.
"""

from __future__ import annotations

import importlib.util
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from openjarvis.tools.storage._stubs import MemoryBackendUnavailable

logger = logging.getLogger(__name__)

_EMBED_OPTIONS = [
    {
        "key": "embed_model",
        "label": "Embedding-Modell (Ollama)",
        "default": "nomic-embed-text",
    },
    {
        "key": "embed_url",
        "label": "Ollama-Adresse",
        "default": "http://localhost:11434",
    },
]

#: id -> UI metadata. ``module`` is probed to decide ``installed``.
BACKENDS: Dict[str, Dict[str, Any]] = {
    "sqlite": {
        "target": "sqlite:SQLiteMemory",
        "label": "SQLite (Standard)",
        "description": "Eine Datei, keine Einrichtung. Für kleine bis mittlere Wissenssammlungen.",
        "size": "klein",
        "needs_service": False,
        "module": None,
        "extra": None,
        "options": [{"key": "db_path", "label": "Speicherort", "default": ""}],
    },
    "lancedb": {
        "target": "lancedb_backend:LanceDBMemory",
        "label": "LanceDB",
        "description": "Vektorsuche in einem lokalen Ordner, ohne Server. Für mittlere bis große Sammlungen.",
        "size": "mittel-groß",
        "needs_service": False,
        "module": "lancedb",
        "extra": "memory-lancedb",
        "options": [{"key": "path", "label": "Ordner", "default": ""}, *_EMBED_OPTIONS],
    },
    "qdrant": {
        "target": "qdrant_backend:QdrantMemory",
        "label": "Qdrant",
        "description": "Vektordatenbank, eingebettet im Ordner oder als lokaler Dienst. Für große Sammlungen.",
        "size": "groß",
        "needs_service": False,
        "module": "qdrant_client",
        "extra": "memory-qdrant",
        "options": [
            {"key": "path", "label": "Ordner (eingebettet)", "default": ""},
            {
                "key": "url",
                "label": "Adresse eines lokalen Qdrant-Dienstes (optional)",
                "default": "",
            },
            *_EMBED_OPTIONS,
        ],
    },
    "pgvector": {
        "target": "pgvector_backend:PgVectorMemory",
        "label": "PostgreSQL + pgvector",
        "description": "Klassische Datenbank mit Vektorsuche. Für sehr große Sammlungen und Mehrbenutzerbetrieb.",
        "size": "sehr groß",
        "needs_service": True,
        "module": "psycopg",
        "extra": "memory-pgvector",
        "options": [
            {
                "key": "dsn",
                "label": "Verbindung",
                "default": "postgresql://localhost/inselhort",
                "secret": True,
            },
            *_EMBED_OPTIONS,
        ],
    },
}


def _config_dir() -> Path:
    from openjarvis.core import config as cfg

    return Path(cfg.DEFAULT_CONFIG_DIR)


def _selection_path() -> Path:
    return _config_dir() / "memory_backend.json"


def load_selection() -> Dict[str, Any]:
    """Return ``{"backend": id, "options": {...}}``; SQLite when nothing saved."""
    try:
        data = json.loads(_selection_path().read_text(encoding="utf-8"))
        if data.get("backend") in BACKENDS:
            return {
                "backend": data["backend"],
                "options": dict(data.get("options") or {}),
            }
    except (OSError, ValueError):
        pass
    return {"backend": "sqlite", "options": {}}


def save_selection(backend: str, options: Dict[str, Any]) -> None:
    path = _selection_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"backend": backend, "options": options}), encoding="utf-8"
    )
    tmp.replace(path)


def is_installed(backend_id: str) -> bool:
    module = BACKENDS[backend_id]["module"]
    return module is None or importlib.util.find_spec(module) is not None


def _clean_options(
    backend_id: str, options: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    allowed = {o["key"] for o in BACKENDS[backend_id]["options"]}
    return {
        k: v for k, v in (options or {}).items() if k in allowed and v not in (None, "")
    }


def build_backend(backend_id: str, options: Optional[Dict[str, Any]] = None):
    """Construct *backend_id*; raises ``MemoryBackendUnavailable`` (friendly text)."""
    if backend_id not in BACKENDS:
        raise ValueError(f"unknown memory backend: {backend_id}")
    # Import the module directly (this also registers it in MemoryRegistry);
    # not via the registry, which tests and reloads may clear.
    module, cls = BACKENDS[backend_id]["target"].split(":")
    mod = importlib.import_module(f"openjarvis.tools.storage.{module}")
    return getattr(mod, cls)(**_clean_options(backend_id, options))


def list_backends(check: bool = False) -> List[Dict[str, Any]]:
    """Describe all backends. ``check=True`` also tries to open the selected one."""
    sel = load_selection()
    out = []
    for bid, meta in BACKENDS.items():
        item = {
            "id": bid,
            "label": meta["label"],
            "description": meta["description"],
            "size": meta["size"],
            "needs_service": meta["needs_service"],
            "options": [
                {k: v for k, v in o.items() if k != "secret" or v}
                for o in meta["options"]
            ],
            "installed": is_installed(bid),
            "selected": bid == sel["backend"],
            "status": "ready" if is_installed(bid) else "not_installed",
            "message": None,
        }
        if check and item["selected"] and item["installed"]:
            try:
                build_backend(bid, sel["options"]).count()
            except MemoryBackendUnavailable as exc:
                item["status"], item["message"] = "error", str(exc)
            except Exception as exc:  # never leak internals to the UI
                logger.warning("memory backend check failed: %s", exc)
                item["status"], item["message"] = (
                    "error",
                    "Der Speicher antwortet nicht.",
                )
        out.append(item)
    return out
