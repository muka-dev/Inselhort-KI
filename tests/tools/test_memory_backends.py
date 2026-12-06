"""Catalog, selection and the embedded vector backends (Qdrant, LanceDB)."""

import hashlib

import pytest

from openjarvis.tools.storage import catalog
from openjarvis.tools.storage._stubs import MemoryBackendUnavailable
from openjarvis.tools.storage.embeddings import Embedder


class FakeEmbedder(Embedder):
    """Deterministic bag-of-words hash embedding (8 dims)."""

    def dim(self):
        return 8

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * 8
            for w in t.lower().split():
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 8] += 1.0
            out.append(v)
        return out


@pytest.fixture(autouse=True)
def _cfg(monkeypatch, tmp_path):
    import openjarvis.core.config as cfg

    monkeypatch.setattr(cfg, "DEFAULT_CONFIG_DIR", tmp_path)


def test_all_backends_registered():
    import importlib

    from openjarvis.core.registry import MemoryRegistry

    for bid, meta in catalog.BACKENDS.items():
        mod = importlib.import_module(
            f"openjarvis.tools.storage.{meta['target'].split(':')[0]}"
        )
        importlib.reload(mod)  # registries are cleared between tests
        assert MemoryRegistry.contains(bid)


def test_catalog_lists_status_and_default():
    items = {b["id"]: b for b in catalog.list_backends()}
    assert set(items) == {"sqlite", "lancedb", "qdrant", "pgvector"}
    assert items["sqlite"]["selected"] and items["sqlite"]["installed"]
    assert sum(b["selected"] for b in items.values()) == 1


def test_selection_roundtrip(tmp_path):
    assert catalog.load_selection()["backend"] == "sqlite"
    catalog.save_selection("lancedb", {"path": str(tmp_path / "x")})
    assert catalog.load_selection() == {
        "backend": "lancedb",
        "options": {"path": str(tmp_path / "x")},
    }


def test_missing_package_is_friendly(monkeypatch):
    import builtins

    real = builtins.__import__

    def fake(name, *a, **k):
        if name.split(".")[0] in {"psycopg", "pgvector"}:
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(MemoryBackendUnavailable) as e:
        catalog.build_backend("pgvector", {})
    for bad in ("pip", "psycopg", "extra", "uv"):
        assert bad not in str(e.value)


def test_unknown_backend_rejected():
    with pytest.raises(ValueError):
        catalog.build_backend("nope")


def _roundtrip(backend):
    a = backend.store("Notfallplan bei Stromausfall", source="a")
    backend.store("Rezept für Apfelkuchen", source="b")
    res = backend.retrieve("Notfallplan Stromausfall", top_k=1)
    assert res and res[0].source == "a"
    assert backend.count() == 2
    assert backend.delete(a) is True
    assert backend.delete(a) is False
    assert backend.count() == 1
    backend.clear()
    assert backend.count() == 0


def test_qdrant_embedded(tmp_path):
    pytest.importorskip("qdrant_client")
    from openjarvis.tools.storage.qdrant_backend import QdrantMemory

    b = QdrantMemory(path=str(tmp_path / "q"), embedder=FakeEmbedder())
    _roundtrip(b)
    b.close()


def test_lancedb_embedded(tmp_path):
    pytest.importorskip("lancedb")
    from openjarvis.tools.storage.lancedb_backend import LanceDBMemory

    _roundtrip(LanceDBMemory(path=str(tmp_path / "l"), embedder=FakeEmbedder()))


def test_api_backends_and_select(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from openjarvis.server.api_routes import memory_router

    app = FastAPI()
    app.include_router(memory_router)
    c = TestClient(app)
    data = c.get("/v1/memory/backends").json()["backends"]
    assert {b["id"] for b in data} == set(catalog.BACKENDS)
    assert c.put("/v1/memory/backend", json={"backend": "nope"}).status_code == 400
    r = c.put("/v1/memory/backend", json={"backend": "sqlite"})
    assert r.status_code == 200
    assert c.get("/v1/memory/config").json()["backend_type"] == "sqlite"
