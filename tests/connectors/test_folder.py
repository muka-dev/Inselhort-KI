"""Tests für FolderConnector (Ordner / Netzlaufwerk)."""

from __future__ import annotations

import os
import time
import zipfile
from pathlib import Path

from openjarvis.connectors.folder import FolderConnector
from openjarvis.core.registry import ConnectorRegistry


def _docx(path: Path, text: str) -> None:
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


def test_registered_and_filesystem():
    ConnectorRegistry.register_value("folder", FolderConnector)
    assert ConnectorRegistry.contains("folder")
    assert FolderConnector.auth_type == "filesystem"


def test_sync_filters_types_and_reads_docx(tmp_path: Path):
    (tmp_path / "a.txt").write_text("hallo", encoding="utf-8")
    (tmp_path / "b.exe").write_text("x")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "c.txt").write_text("versteckt")
    sub = tmp_path / "sub"
    sub.mkdir()
    _docx(sub / "d.docx", "Vertrag Müller")
    docs = list(FolderConnector(str(tmp_path)).sync())
    assert {d.doc_id for d in docs} == {"folder:a.txt", "folder:sub/d.docx"}
    assert "Vertrag Müller" in next(d for d in docs if d.title == "d").content


def test_incremental_since(tmp_path: Path):
    old = tmp_path / "old.txt"
    old.write_text("alt")
    os.utime(old, (1_000_000, 1_000_000))
    time.sleep(0.01)
    (tmp_path / "new.txt").write_text("neu")
    conn = FolderConnector(str(tmp_path))
    first = list(conn.sync())
    assert len(first) == 2
    since = first[0].timestamp.replace(year=2020)
    assert [d.doc_id for d in conn.sync(since=since)] == ["folder:new.txt"]


def test_symlink_not_followed(tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("geheim")
    root = tmp_path / "root"
    root.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
        (root / "f.txt").symlink_to(outside / "secret.txt")
    except OSError:
        return
    assert list(FolderConnector(str(root)).sync()) == []


def test_allowlist(tmp_path: Path, monkeypatch):
    ok = tmp_path / "ok"
    ok.mkdir()
    bad = tmp_path / "bad"
    bad.mkdir()
    monkeypatch.setenv("INSELHORT_FOLDER_ROOTS", str(ok))
    assert FolderConnector(str(ok)).is_connected()
    assert not FolderConnector(str(bad)).is_connected()
    assert list(FolderConnector(str(bad)).sync()) == []


def test_unreadable_file_skipped(tmp_path: Path):
    (tmp_path / "kaputt.docx").write_text("kein zip")
    (tmp_path / "ok.txt").write_text("fein")
    docs = list(FolderConnector(str(tmp_path)).sync())
    assert [d.doc_id for d in docs] == ["folder:ok.txt"]


def test_current_doc_ids_and_prune(tmp_path: Path):
    from openjarvis.connectors.pipeline import IngestionPipeline
    from openjarvis.connectors.store import KnowledgeStore
    from openjarvis.connectors.sync_engine import SyncEngine

    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("alpha")
    (root / "b.txt").write_text("beta")
    store = KnowledgeStore(str(tmp_path / "k.db"))
    engine = SyncEngine(IngestionPipeline(store), state_db=str(tmp_path / "s.db"))
    conn = FolderConnector(str(root))
    engine.sync(conn)
    assert store.doc_ids_for_source("folder") == {"folder:a.txt", "folder:b.txt"}
    (root / "b.txt").unlink()
    engine.sync(conn)
    assert store.doc_ids_for_source("folder") == {"folder:a.txt"}
    # leerer/nicht erreichbarer Share löscht nichts
    (root / "a.txt").unlink()
    engine.sync(conn)
    assert store.doc_ids_for_source("folder") == {"folder:a.txt"}


def test_no_prune_when_walk_incomplete(tmp_path: Path):
    (tmp_path / "a.txt").write_text("x")
    conn = FolderConnector(str(tmp_path))
    gen = conn.sync()
    next(gen)  # nicht zu Ende iteriert
    assert conn.current_doc_ids() is None


def test_ocr_used_for_scanned_pdf(tmp_path: Path, monkeypatch):
    import sys
    import types

    from openjarvis.connectors import folder

    class Page:
        def extract_text(self):
            return ""

    class Pdf:
        pages = [Page(), Page()]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    fake = types.SimpleNamespace(open=lambda p: Pdf())
    monkeypatch.setitem(sys.modules, "pdfplumber", fake)
    monkeypatch.setattr(folder, "_ocr_available", lambda: True)
    monkeypatch.setattr(folder, "_ocr_page", lambda page: "Gescannter Text Seite")
    f = tmp_path / "scan.pdf"
    f.write_bytes(b"%PDF")
    assert folder._read_pdf(f).count("Gescannter Text Seite") == 2
    monkeypatch.setattr(folder, "_ocr_available", lambda: False)
    assert folder._read_pdf(f).strip() == ""


def _extf(path: Path) -> None:
    head = (
        '"EXTF";700;21;"Buchungsstapel";12;20250301;;"RE";"";"";1001;5005;'
        '20250101;4;20250101;20250131;"Januar";"";;;"EUR"\r\n'
    )
    cols = (
        '"Umsatz (ohne Soll/Haben-Kz)";"Soll/Haben-Kennzeichen";"Konto";'
        '"Gegenkonto (ohne BU-Schlüssel)";"Belegdatum";"Buchungstext"\r\n'
    )
    row = '1234,56;"S";1200;8400;1501;"Müller; Honorar"\r\n'
    path.write_bytes((head + cols + row).encode("cp1252"))


def test_datev_extf_cp1252(tmp_path: Path):
    _extf(tmp_path / "EXTF_Buchungen.csv")
    (tmp_path / "plain.csv").write_text("a;b\n1;2\n")
    docs = {d.doc_id: d for d in FolderConnector(str(tmp_path)).sync()}
    d = docs["folder:EXTF_Buchungen.csv"]
    assert d.doc_type == "datev_export"
    assert d.metadata["mandant"] == "5005"
    assert d.metadata["von"] == "01.01.2025"
    assert "Buchungsstapel" in d.content
    assert "Buchungstext: Müller; Honorar" in d.content
    assert "Konto: 1200" in d.content
    assert docs["folder:plain.csv"].doc_type == "document"


def test_gobd_index_xml(tmp_path: Path):
    (tmp_path / "index.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<DataSet><Media><Name>CD1</Name>'
        "<Table><URL>konten.csv</URL><Name>Konten</Name>"
        "<VariableLength><ColumnDelimiter>;</ColumnDelimiter>"
        "<TextEncapsulator>&quot;</TextEncapsulator>"
        "<VariablePrimaryKey><Name>Konto</Name></VariablePrimaryKey>"
        "<VariableColumn><Name>Bezeichnung</Name></VariableColumn>"
        "</VariableLength></Table></Media></DataSet>",
        encoding="utf-8",
    )
    table = '1200;"Bank"\r\n8400;"Erlöse"\r\n'
    (tmp_path / "konten.csv").write_bytes(table.encode("cp1252"))
    docs = list(FolderConnector(str(tmp_path)).sync())
    assert [d.doc_id for d in docs] == ["folder:konten.csv"]
    assert docs[0].title == "GoBD Konten"
    assert "Konto: 8400 | Bezeichnung: Erlöse" in docs[0].content


def test_saved_folders_persist_and_are_separate(tmp_path: Path, monkeypatch):
    from openjarvis.connectors import folder as fm

    monkeypatch.setattr(fm, "FOLDERS_FILE", tmp_path / "folders.json")
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "x.txt").write_text("eins")
    (b / "x.txt").write_text("zwei")
    ida = fm.add_folder(str(a))
    idb = fm.add_folder(str(b))
    assert ida != idb and fm.add_folder(str(a)) == ida  # kein Duplikat

    # Neustart simulieren: Registry leer, Datei bleibt
    for cid in (ida, idb):
        ConnectorRegistry._entries().pop(cid)
    fm.register_saved_folders()
    ca = ConnectorRegistry.get(ida)()
    assert ca.display_name == str(a) and ca.is_connected()
    docs = list(ca.sync()) + list(ConnectorRegistry.get(idb)().sync())
    assert len({d.doc_id for d in docs}) == 2  # gleiche Dateinamen kollidieren nicht
    assert {d.source for d in docs} == {ida, idb}

    ca.disconnect()
    assert [f["path"] for f in fm.load_folders()] == [str(b)]
    assert not ConnectorRegistry.contains(ida)


def test_saved_folder_unreachable_is_sync_error(tmp_path: Path, monkeypatch):
    from openjarvis.connectors import folder as fm

    monkeypatch.setattr(fm, "FOLDERS_FILE", tmp_path / "folders.json")
    d = tmp_path / "gone"
    d.mkdir()
    cid = fm.add_folder(str(d))
    d.rmdir()
    conn = ConnectorRegistry.get(cid)()
    assert conn.is_connected()  # Kachel bleibt sichtbar
    import pytest

    with pytest.raises(OSError):
        list(conn.sync())
