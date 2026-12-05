"""Shared base for embedding-based memory backends (pgvector, Qdrant, LanceDB).

Subclasses only implement the five storage primitives; embedding, events and
the :class:`MemoryBackend` contract live here. Embeddings come from a local
:class:`Embedder` (default: Ollama ``nomic-embed-text``), so nothing leaves
the box.
"""

from __future__ import annotations

import json
import logging
import uuid
from abc import abstractmethod
from typing import Any, Dict, List, Optional

from openjarvis.core.events import EventType, get_event_bus
from openjarvis.tools.storage._stubs import (
    MemoryBackend,
    MemoryBackendUnavailable,
    RetrievalResult,
)
from openjarvis.tools.storage.embeddings import Embedder, OllamaEmbedder

logger = logging.getLogger(__name__)


def require_package(module: str, extra: str, label: str) -> Any:
    """Import *module* or raise a customer-friendly error (details to the log)."""
    import importlib

    try:
        return importlib.import_module(module)
    except ImportError as exc:
        logger.warning(
            "%s: package %r missing (extra %r): %s", label, module, extra, exc
        )
        raise MemoryBackendUnavailable(
            f"Der Speichertyp „{label}“ ist auf dieser Box nicht installiert."
        ) from exc


def default_embedder(options: Dict[str, Any]) -> Embedder:
    return OllamaEmbedder(
        model=options.get("embed_model") or "nomic-embed-text",
        base_url=options.get("embed_url") or "http://localhost:11434",
    )


class VectorMemoryBase(MemoryBackend):
    """Embedding-backed store; subclasses provide the storage primitives."""

    def __init__(self, embedder: Optional[Embedder] = None, **options: Any) -> None:
        self._embedder = embedder or default_embedder(options)
        self._dim: Optional[int] = None

    # -- helpers ---------------------------------------------------------
    def _embed(self, text: str) -> List[float]:
        vec = self._embedder.embed([text])[0]
        return [float(x) for x in vec]

    def _vector_dim(self) -> int:
        if self._dim is None:
            self._dim = int(self._embedder.dim())
        return self._dim

    # -- primitives ------------------------------------------------------
    @abstractmethod
    def _add(
        self,
        doc_id: str,
        vec: List[float],
        content: str,
        source: str,
        meta: Dict[str, Any],
    ) -> None: ...

    @abstractmethod
    def _search(self, vec: List[float], top_k: int) -> List[RetrievalResult]: ...

    @abstractmethod
    def _remove(self, doc_id: str) -> bool: ...

    @abstractmethod
    def _wipe(self) -> None: ...

    @abstractmethod
    def count(self) -> int: ...

    # -- MemoryBackend ---------------------------------------------------
    def store(
        self,
        content: str,
        *,
        source: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        doc_id = str(uuid.uuid4())
        self._add(doc_id, self._embed(content), content, source, metadata or {})
        get_event_bus().publish(
            EventType.MEMORY_STORE,
            {"backend": self.backend_id, "doc_id": doc_id, "source": source},
        )
        return doc_id

    def retrieve(
        self, query: str, *, top_k: int = 5, **kwargs: Any
    ) -> List[RetrievalResult]:
        if not query.strip():
            return []
        results = self._search(self._embed(query), top_k)
        get_event_bus().publish(
            EventType.MEMORY_RETRIEVE,
            {"backend": self.backend_id, "query": query, "num_results": len(results)},
        )
        return results

    def delete(self, doc_id: str) -> bool:
        return self._remove(doc_id)

    def clear(self) -> None:
        self._wipe()

    def close(self) -> None:
        pass


def dumps(meta: Dict[str, Any]) -> str:
    return json.dumps(meta or {}, ensure_ascii=False)


def loads(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
