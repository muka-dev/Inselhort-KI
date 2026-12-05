"""SQLiteMemory muss ohne die native Rust-Erweiterung funktionieren (inselhort)."""

from __future__ import annotations

import pytest

import openjarvis._rust_bridge as bridge
from openjarvis.tools.storage.sqlite import SQLiteMemory


@pytest.fixture()
def mem(tmp_path, monkeypatch):
    def _missing():
        raise ImportError("no rust")

    monkeypatch.setattr(bridge, "get_rust_module", _missing)
    return SQLiteMemory(tmp_path / "sub" / "dir" / "memory.db")


def test_store_retrieve_without_rust(mem):
    doc_id = mem.store(
        "Die Kanzlei archiviert Mandate zehn Jahre", source="notiz", metadata={"a": 1}
    )
    assert doc_id
    res = mem.retrieve("Mandate archiviert", top_k=3)
    assert res and res[0].source == "notiz" and res[0].metadata == {"a": 1}
    assert mem.count() == 1


def test_special_characters_do_not_break_query(mem):
    mem.store("user's note AND more", source="s")
    assert mem.retrieve("user's AND OR NOT ( \"") is not None


def test_delete_clear_replace_source(mem):
    a = mem.store("alpha text", source="x")
    mem.store("beta text", source="y")
    ids = mem.replace_source("x", [("gamma text", None), ("delta text", None)])
    assert len(ids) == 2 and mem.count() == 3
    assert mem.delete(ids[0]) and not mem.delete(a)
    mem.clear()
    assert mem.count() == 0


def test_persists_across_instances(tmp_path, monkeypatch):
    def _missing():
        raise ImportError

    monkeypatch.setattr(bridge, "get_rust_module", _missing)
    p = tmp_path / "a" / "memory.db"
    SQLiteMemory(p).store("bleibt erhalten", source="s")
    assert SQLiteMemory(p).count() == 1
