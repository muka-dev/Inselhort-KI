"""LanceDB memory backend — embedded, one local folder, no server."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, List, Optional

from openjarvis.core.registry import MemoryRegistry
from openjarvis.tools.storage._stubs import RetrievalResult
from openjarvis.tools.storage._vector import (
    VectorMemoryBase,
    dumps,
    loads,
    require_package,
)
from openjarvis.tools.storage.embeddings import Embedder


@MemoryRegistry.register("lancedb")
class LanceDBMemory(VectorMemoryBase):
    backend_id = "lancedb"

    def __init__(
        self,
        path: str = "",
        table: str = "inselhort",
        embedder: Optional[Embedder] = None,
        **options: Any,
    ) -> None:
        super().__init__(embedder, **options)
        lancedb = require_package("lancedb", "memory-lancedb", "LanceDB")
        if not path:
            from openjarvis.core import config as cfg

            path = str(Path(cfg.DEFAULT_CONFIG_DIR) / "lancedb")
        Path(path).mkdir(parents=True, exist_ok=True)
        self._db = lancedb.connect(path)
        self._name = table

    def _table(self):
        if self._name in self._db.table_names():
            return self._db.open_table(self._name)
        return None

    def _add(self, doc_id, vec, content, source, meta) -> None:
        row = {
            "id": doc_id,
            "vector": vec,
            "content": content,
            "source": source,
            "metadata": dumps(meta),
        }
        table = self._table()
        if table is None:
            self._db.create_table(self._name, data=[row])
        else:
            table.add([row])

    @staticmethod
    def _count_rows(table) -> int:
        return int(table.count_rows())

    @staticmethod
    def _ids(table) -> set:
        return set(table.to_arrow().column("id").to_pylist())

    def _search(self, vec, top_k) -> List[RetrievalResult]:
        table = self._table()
        if table is None:
            return []
        rows = table.search(vec).metric("cosine").limit(top_k).to_list()
        return [
            RetrievalResult(
                content=r["content"],
                score=1.0 - float(r["_distance"]),
                source=r.get("source", ""),
                metadata=loads(r.get("metadata")),
            )
            for r in rows
        ]

    def _remove(self, doc_id: str) -> bool:
        table = self._table()
        uuid.UUID(doc_id)  # ids are UUIDs; also guards the filter below
        if table is None or doc_id not in self._ids(table):
            return False
        table.delete(f"id = '{doc_id}'")
        return True

    def _wipe(self) -> None:
        if self._name in self._db.table_names():
            self._db.drop_table(self._name)

    def count(self) -> int:
        table = self._table()
        return 0 if table is None else self._count_rows(table)


__all__ = ["LanceDBMemory"]
