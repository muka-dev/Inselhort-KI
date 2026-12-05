"""PostgreSQL + pgvector memory backend (local server, e.g. in the box stack)."""

from __future__ import annotations

import logging
import uuid
from typing import Any, List, Optional

from openjarvis.core.registry import MemoryRegistry
from openjarvis.tools.storage._stubs import MemoryBackendUnavailable, RetrievalResult
from openjarvis.tools.storage._vector import (
    VectorMemoryBase,
    dumps,
    loads,
    require_package,
)
from openjarvis.tools.storage.embeddings import Embedder

logger = logging.getLogger(__name__)


@MemoryRegistry.register("pgvector")
class PgVectorMemory(VectorMemoryBase):
    backend_id = "pgvector"

    def __init__(
        self,
        dsn: str = "",
        table: str = "inselhort_memory",
        embedder: Optional[Embedder] = None,
        **options: Any,
    ) -> None:
        super().__init__(embedder, **options)
        if not table.isidentifier():
            raise ValueError("invalid table name")
        self._psycopg = require_package("psycopg", "memory-pgvector", "PostgreSQL")
        self._pgvector = require_package(
            "pgvector.psycopg", "memory-pgvector", "PostgreSQL"
        )
        self._dsn = dsn or "postgresql://localhost/inselhort"
        self._table = table
        self._ready = False
        try:
            self._conn = self._psycopg.connect(self._dsn, autocommit=True)
        except Exception as exc:  # server down, wrong credentials, ...
            logger.warning("PostgreSQL connect failed: %s", exc)
            raise MemoryBackendUnavailable(
                "Die Verbindung zur Datenbank (PostgreSQL) ist nicht möglich."
            ) from exc

    def _ensure(self) -> None:
        if self._ready:
            return
        self._conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        self._pgvector.register_vector(self._conn)
        self._conn.execute(
            f"CREATE TABLE IF NOT EXISTS {self._table} ("
            "id TEXT PRIMARY KEY, content TEXT NOT NULL, source TEXT DEFAULT '', "
            f"metadata TEXT DEFAULT '{{}}', embedding vector({self._vector_dim()}))"
        )
        self._ready = True

    def _add(self, doc_id, vec, content, source, meta) -> None:
        self._ensure()
        self._conn.execute(
            f"INSERT INTO {self._table} (id, content, source, metadata, embedding) "
            "VALUES (%s, %s, %s, %s, %s)",
            (doc_id, content, source, dumps(meta), vec),
        )

    def _search(self, vec, top_k) -> List[RetrievalResult]:
        self._ensure()
        rows = self._conn.execute(
            f"SELECT content, source, metadata, 1 - (embedding <=> %s::vector) "
            f"FROM {self._table} ORDER BY embedding <=> %s::vector LIMIT %s",
            (vec, vec, int(top_k)),
        ).fetchall()
        return [
            RetrievalResult(
                content=c, score=float(s), source=src or "", metadata=loads(m)
            )
            for c, src, m, s in rows
        ]

    def _remove(self, doc_id: str) -> bool:
        self._ensure()
        uuid.UUID(doc_id)
        return (
            self._conn.execute(
                f"DELETE FROM {self._table} WHERE id = %s", (doc_id,)
            ).rowcount
            > 0
        )

    def _wipe(self) -> None:
        self._ensure()
        self._conn.execute(f"TRUNCATE {self._table}")

    def count(self) -> int:
        self._ensure()
        return int(
            self._conn.execute(f"SELECT COUNT(*) FROM {self._table}").fetchone()[0]
        )

    def close(self) -> None:
        self._conn.close()


__all__ = ["PgVectorMemory"]
