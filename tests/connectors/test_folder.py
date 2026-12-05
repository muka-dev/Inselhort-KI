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
