"""SQLite/FTS5 memory backend — zero-dependency default."""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from openjarvis.core.events import EventType, get_event_bus
from openjarvis.core.registry import MemoryRegistry
from openjarvis.tools.storage._stubs import (
    MemoryBackend,
    MemoryBackendUnavailable,
    RetrievalResult,
)

logger = logging.getLogger(__name__)


def _check_fts5(conn: sqlite3.Connection) -> bool:
    """Return True if the SQLite build includes FTS5."""
    try:
        opts = conn.execute("PRAGMA compile_options").fetchall()
        return any("FTS5" in o[0].upper() for o in opts)
    except sqlite3.Error:
        return False


class _PySQLiteImpl:
    """Pure-Python twin of the Rust ``SQLiteMemory`` (same schema, same API).

    Used when the native ``openjarvis_rust`` extension is not installed, so the
    box works out of the box on a plain ``pip``/``uv`` install. The on-disk
    format is identical, so a DB written by either implementation can be opened
    by the other.
    """

    def __init__(self, db_path: str) -> None:
        path = os.path.expanduser(db_path)
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
        if not _check_fts5(self._conn):
            self._conn.close()
            raise MemoryBackendUnavailable("SQLite build without FTS5 support")
        if path != ":memory:":
            try:
                self._conn.execute("PRAGMA journal_mode=WAL").fetchone()
            except sqlite3.Error:
                logger.warning("WAL mode unavailable for %s", path)
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                source TEXT DEFAULT '',
                metadata TEXT DEFAULT '{}',
                created_at REAL DEFAULT (julianday('now'))
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
                content, source, tokenize='porter unicode61'
            );
            """
        )
        self._conn.commit()

    def _insert(self, content: str, source: str, meta_json: Optional[str]) -> str:
        doc_id = str(uuid.uuid4())
        cur = self._conn.execute(
            "INSERT INTO documents (id, content, source, metadata) VALUES (?, ?, ?, ?)",
            (doc_id, content, source, meta_json or "{}"),
        )
        self._conn.execute(
            "INSERT INTO documents_fts (rowid, content, source) VALUES (?, ?, ?)",
            (cur.lastrowid, content, source),
        )
        return doc_id

    def store(self, content: str, source: str, meta_json: Optional[str]) -> str:
        with self._lock, self._conn:
            return self._insert(content, source, meta_json)

    def replace_source(
        self, source: str, payload: List[tuple[str, Optional[str]]]
    ) -> List[str]:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM documents_fts WHERE rowid IN "
                "(SELECT rowid FROM documents WHERE source = ?)",
                (source,),
            )
            self._conn.execute("DELETE FROM documents WHERE source = ?", (source,))
            return [self._insert(c, source, m) for c, m in payload]

    def retrieve(self, query: str, top_k: int) -> str:
        words = [w for w in re.split(r"[\W_]+", query) if w]
        if not words:
            return "[]"
        with self._lock:
            rows = self._conn.execute(
                "SELECT d.content, d.source, d.metadata, "
                "bm25(documents_fts, 1.0, 0.5) * -1 AS score "
                "FROM documents_fts f JOIN documents d ON d.rowid = f.rowid "
                "WHERE documents_fts MATCH ? "
                "ORDER BY bm25(documents_fts, 1.0, 0.5) LIMIT ?",
                (" OR ".join(words), int(top_k)),
            ).fetchall()
        return json.dumps(
            [
                {
                    "content": c,
                    "source": s or "",
                    "metadata": m or "{}",
                    "score": float(sc or 0.0),
                }
                for c, s, m, sc in rows
            ]
        )

    def delete(self, doc_id: str) -> bool:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM documents_fts WHERE rowid = "
                "(SELECT rowid FROM documents WHERE id = ?)",
                (doc_id,),
            )
            return (
                self._conn.execute(
                    "DELETE FROM documents WHERE id = ?", (doc_id,)
                ).rowcount
                > 0
            )

    def clear(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM documents_fts")
            self._conn.execute("DELETE FROM documents")

    def count(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]


@MemoryRegistry.register("sqlite")
class SQLiteMemory(MemoryBackend):
    """Full-text search memory backend using SQLite FTS5.

    Native Rust implementation when available, otherwise a pure-Python one
    built on the standard ``sqlite3`` module — no extra dependencies.
    """

    backend_id: str = "sqlite"

    def __init__(self, db_path: str | Path = "") -> None:
        if not db_path:
            from openjarvis.core.config import DEFAULT_CONFIG_DIR

            db_path = str(DEFAULT_CONFIG_DIR / "memory.db")

        self._db_path = str(db_path)

        from openjarvis._rust_bridge import get_rust_module

        # Prefer the native Rust backend; without it use the pure-Python twin
        # (same schema and API) so memory works after a plain install. Only the
        # log gets technical detail, never the customer (see MemoryBackendUnavailable).
        try:
            self._rust_impl = get_rust_module().SQLiteMemory(self._db_path)
        except ImportError:
            logger.info("openjarvis_rust not installed; using Python memory backend")
            self._rust_impl = _PySQLiteImpl(self._db_path)
        self._conn = None  # type: ignore[assignment]

    def _create_tables(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS documents (
                id       TEXT PRIMARY KEY,
                content  TEXT NOT NULL,
                source   TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts
            USING fts5(
                content,
                source,
                tokenize='porter unicode61'
            );
        """)

    def store(
        self,
        content: str,
        *,
        source: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Persist *content* and return a unique document id."""
        meta_json = json.dumps(metadata) if metadata else None
        doc_id = self._rust_impl.store(content, source, meta_json)
        bus = get_event_bus()
        bus.publish(
            EventType.MEMORY_STORE,
            {
                "backend": self.backend_id,
                "doc_id": doc_id,
                "source": source,
            },
        )
        return doc_id

    def replace_source(
        self,
        source: str,
        documents: List[tuple[str, Optional[Dict[str, Any]]]],
    ) -> List[str]:
        """Atomically replace all documents associated with *source*."""
        payload = [
            (content, json.dumps(metadata) if metadata else None)
            for content, metadata in documents
        ]
        doc_ids = self._rust_impl.replace_source(source, payload)
        bus = get_event_bus()
        for doc_id in doc_ids:
            bus.publish(
                EventType.MEMORY_STORE,
                {
                    "backend": self.backend_id,
                    "doc_id": doc_id,
                    "source": source,
                },
            )
        return doc_ids

    def retrieve(
        self,
        query: str,
        *,
        top_k: int = 5,
        **kwargs: Any,
    ) -> List[RetrievalResult]:
        """Search via FTS5 MATCH with BM25 ranking — always via Rust backend."""
        if not query.strip():
            return []

        from openjarvis._rust_bridge import retrieval_results_from_json

        results = retrieval_results_from_json(
            self._rust_impl.retrieve(query, top_k),
        )
        bus = get_event_bus()
        bus.publish(
            EventType.MEMORY_RETRIEVE,
            {
                "backend": self.backend_id,
                "query": query,
                "num_results": len(results),
            },
        )
        return results

    def delete(self, doc_id: str) -> bool:
        """Delete a document by id — always via Rust backend."""
        return self._rust_impl.delete(doc_id)

    def clear(self) -> None:
        """Remove all stored documents — always via Rust backend."""
        self._rust_impl.clear()

    def count(self) -> int:
        """Return the number of stored documents — always via Rust backend."""
        return self._rust_impl.count()

    def close(self) -> None:
        """Close the database connection."""
        pass


__all__ = ["SQLiteMemory"]
