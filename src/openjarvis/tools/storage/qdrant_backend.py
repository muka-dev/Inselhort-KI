"""Qdrant memory backend — embedded (local folder) or a local Qdrant server."""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional

from openjarvis.core.registry import MemoryRegistry
from openjarvis.tools.storage._stubs import RetrievalResult
from openjarvis.tools.storage._vector import VectorMemoryBase, require_package
from openjarvis.tools.storage.embeddings import Embedder


@MemoryRegistry.register("qdrant")
class QdrantMemory(VectorMemoryBase):
    backend_id = "qdrant"

    def __init__(
        self,
        path: str = "",
        url: str = "",
        collection: str = "inselhort",
        embedder: Optional[Embedder] = None,
        **options: Any,
    ) -> None:
        super().__init__(embedder, **options)
        qc = require_package("qdrant_client", "memory-qdrant", "Qdrant")
        self._models = require_package(
            "qdrant_client.models", "memory-qdrant", "Qdrant"
        )
        if url:
            self._client = qc.QdrantClient(url=url)
        else:
            if not path:
                from openjarvis.core import config as cfg

                path = str(Path(cfg.DEFAULT_CONFIG_DIR) / "qdrant")
            Path(path).mkdir(parents=True, exist_ok=True)
            self._client = qc.QdrantClient(path=path)
        self._collection = collection
        self._ready = False

    def _ensure(self) -> None:
        if self._ready:
            return
        if not self._client.collection_exists(self._collection):
            self._client.create_collection(
                self._collection,
                vectors_config=self._models.VectorParams(
                    size=self._vector_dim(), distance=self._models.Distance.COSINE
                ),
            )
        self._ready = True

    def _add(self, doc_id, vec, content, source, meta) -> None:
        self._ensure()
        self._client.upsert(
            self._collection,
            points=[
                self._models.PointStruct(
                    id=doc_id,
                    vector=vec,
                    payload={"content": content, "source": source, "metadata": meta},
                )
            ],
        )

    def _search(self, vec, top_k) -> List[RetrievalResult]:
        self._ensure()
        res = self._client.query_points(self._collection, query=vec, limit=top_k)
        return [
            RetrievalResult(
                content=p.payload.get("content", ""),
                score=float(p.score),
                source=p.payload.get("source", ""),
                metadata=p.payload.get("metadata", {}),
            )
            for p in res.points
        ]

    def _remove(self, doc_id: str) -> bool:
        self._ensure()
        if not self._client.retrieve(self._collection, ids=[doc_id]):
            return False
        self._client.delete(
            self._collection,
            points_selector=self._models.PointIdsList(points=[doc_id]),
        )
        return True

    def _wipe(self) -> None:
        if self._client.collection_exists(self._collection):
            self._client.delete_collection(self._collection)
        self._ready = False

    def count(self) -> int:
        if not self._client.collection_exists(self._collection):
            return 0
        return int(self._client.count(self._collection, exact=True).count)

    def close(self) -> None:
        self._client.close()


__all__ = ["QdrantMemory"]
