"""Chat-Kontext aus knowledge.db: Notizen aus Ordnern werden gefunden."""

from __future__ import annotations

from datetime import datetime, timezone

from openjarvis.connectors.store import KnowledgeStore
from openjarvis.tools.storage.knowledge_backend import (
    CombinedContextBackend,
    KnowledgeContextBackend,
)


def _seed(path):
    store = KnowledgeStore(str(path))
    store.store(
        "# Notfallplan Stromausfall\n- Taschenlampen und Batterien lagern",
        source="folder-x",
        doc_type="document",
        doc_id="folder-x:wissen/notfallplan.md",
        title="notfallplan",
        timestamp=datetime(2026, 12, 19, tzinfo=timezone.utc),
    )
    store.close()


def test_finds_note_for_natural_question(tmp_path):
    db = tmp_path / "knowledge.db"
    _seed(db)
    hits = KnowledgeContextBackend(db).retrieve(
        "Was steht in meinem Notfallplan bei Stromausfall?", top_k=3
    )
    assert hits and "Taschenlampen" in hits[0].content


def test_missing_db_is_empty(tmp_path):
    assert KnowledgeContextBackend(tmp_path / "nope.db").retrieve("x") == []


def test_combined_ignores_none_and_sorts(tmp_path):
    db = tmp_path / "knowledge.db"
    _seed(db)
    combined = CombinedContextBackend(None, KnowledgeContextBackend(db))
    assert combined.retrieve("Notfallplan Stromausfall", top_k=1)


def _seed_two(path):
    store = KnowledgeStore(str(path))
    store.store(
        "# Notfallplan Stromausfall\n- Stromausfall: Taschenlampen und Batterien",
        source="folder-x",
        doc_type="document",
        doc_id="folder-x:wissen/notfallplan.md",
        title="notfallplan",
        timestamp=datetime(2026, 12, 19, tzinfo=timezone.utc),
    )
    store.store(
        "# Datenampel\nKI-Verantwortung: Daten sind rot, gelb oder grün. "
        + "Füllwort " * 40
        + "Ausfall",
        source="folder-x",
        doc_type="document",
        doc_id="folder-x:wissen/datenampel.md",
        title="datenampel",
        timestamp=datetime(2026, 12, 19, tzinfo=timezone.utc),
    )
    store.close()


def test_context_blocks_carry_filename(tmp_path):
    db = tmp_path / "knowledge.db"
    _seed(db)
    hits = KnowledgeContextBackend(db).retrieve("Notfallplan Stromausfall")
    assert hits[0].source == "notfallplan.md"


def test_low_score_documents_dropped(tmp_path):
    db = tmp_path / "knowledge.db"
    _seed_two(db)
    hits = KnowledgeContextBackend(db).retrieve(
        "Was steht in meinem Notfallplan bei Stromausfall?", top_k=5
    )
    sources = {h.source for h in hits}
    assert "notfallplan.md" in sources
    assert "datenampel.md" not in sources
