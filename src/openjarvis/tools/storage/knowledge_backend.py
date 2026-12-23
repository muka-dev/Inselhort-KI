"""Chat-Kontext aus den eingebundenen Datenquellen (``knowledge.db``).

Die automatische Einspeisung (``inject_context``) las bisher nur ``memory.db``.
Notizen aus eingebundenen Ordnern liegen aber in ``knowledge.db`` und waren für
den Chat nur über ein Werkzeug erreichbar, das kleine Modelle nicht aufrufen.
Dieser Adapter sucht lokal (SQLite FTS5/BM25) und reicht die Treffer als
Kontext durch. Es verlässt nichts den Rechner.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import Any, List, Optional

from openjarvis.tools.storage._stubs import RetrievalResult
from openjarvis.tools.storage.context import sanitize_label

logger = logging.getLogger(__name__)

# Nur Dokumente, deren bester Treffer mindestens diesen Anteil des besten
# Scores erreicht, kommen in den Kontext (verhindert Fremdkontext).
MIN_RELATIVE_SCORE = 0.5


def _doc_id(result: RetrievalResult) -> str:
    meta = result.metadata if isinstance(result.metadata, dict) else {}
    return str(meta.get("doc_id") or "")


def _filename(result: RetrievalResult) -> str:
    """Dateiname des Treffers (aus doc_id, sonst Titel, sonst Quelle), bereinigt."""
    meta = result.metadata if isinstance(result.metadata, dict) else {}
    doc_id = _doc_id(result)
    if doc_id:
        name = sanitize_label(
            doc_id.split(":", 1)[-1].replace("\\", "/").rsplit("/", 1)[-1]
        )
        if name:
            return name
    return sanitize_label(meta.get("title") or result.source or "")


def _label_and_filter(results: List[RetrievalResult]) -> List[RetrievalResult]:
    """Setzt den Dateinamen als ``source`` und entfernt schwache Dokumente.

    Gewertet wird je Dokument (volle ``doc_id``), nicht je Dateiname.
    """
    if not results:
        return []
    best: dict = {}
    for r in results:
        key = _doc_id(r) or _filename(r)
        best[key] = max(best.get(key, r.score), r.score)
    top = max(best.values())
    cutoff = top * MIN_RELATIVE_SCORE if top > 0 else None
    kept = []
    for r in results:
        key = _doc_id(r) or _filename(r)
        if cutoff is None or best[key] >= cutoff:
            kept.append(replace(r, source=_filename(r) or r.source))
    return kept


class KnowledgeContextBackend:
    """Nur-lesender ``retrieve``-Adapter für ``KnowledgeStore``."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        if db_path is None:
            from openjarvis.core.paths import get_config_dir

            db_path = get_config_dir() / "knowledge.db"
        self._db_path = Path(db_path)

    def available(self) -> bool:
        return self._db_path.is_file()

    def retrieve(
        self, query: str, *, top_k: int = 5, **kwargs: Any
    ) -> List[RetrievalResult]:
        if not self.available():
            return []
        from openjarvis.connectors.store import KnowledgeStore

        store = KnowledgeStore(str(self._db_path))
        try:
            return _label_and_filter(list(store.retrieve(query, top_k=top_k)))
        except Exception:  # noqa: BLE001 - Chat darf nie an der Suche scheitern
            logger.warning(
                "Knowledge-Suche für Chat-Kontext fehlgeschlagen", exc_info=True
            )
            return []
        finally:
            try:
                store.close()
            except Exception:  # noqa: BLE001
                pass


class CombinedContextBackend:
    """Fasst mehrere Backends zusammen, bestes Ergebnis zuerst."""

    def __init__(self, *backends: Optional[Any]) -> None:
        self._backends = [b for b in backends if b is not None]

    def retrieve(
        self, query: str, *, top_k: int = 5, **kwargs: Any
    ) -> List[RetrievalResult]:
        merged: List[RetrievalResult] = []
        for backend in self._backends:
            try:
                merged.extend(backend.retrieve(query, top_k=top_k))
            except Exception:  # noqa: BLE001
                logger.warning("Kontext-Backend übersprungen", exc_info=True)
        merged.sort(key=lambda r: r.score, reverse=True)
        return merged[:top_k]
