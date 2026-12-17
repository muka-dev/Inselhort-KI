"""Lokales Einlesen von Verkäuferunterlagen. Kein Netzwerk.
Dateinamen kommen im Ergebnis nicht vor.

Dokumente bekommen neutrale Labels („Dokument 1“), weil Dateinamen oft Personen oder
Firmen tragen. Der Dateiname verlässt dieses Modul nie.
"""

from __future__ import annotations

import csv
import email
import io
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from email import policy
from pathlib import Path
from xml.etree import ElementTree as ET

from openjarvis.connectors.folder import _read_docx, _read_pdf, _read_text

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
SUPPORTED = {
    ".pdf",
    ".docx",
    ".csv",
    ".txt",
    ".md",
    ".eml",
    ".ods",
    ".xlsx",
} | IMAGE_SUFFIXES

_NS_TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
_NS_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_NS_SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


@dataclass(frozen=True)
class Doc:
    label: str
    kind: str
    text: str
    note: str = ""


def _rows_to_text(rows: list[list[str]]) -> str:
    return "\n".join(" | ".join(c for c in row) for row in rows if any(row))


def _csv(path: Path) -> str:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    delim = ";" if raw.count(";") > raw.count(",") else ","
    return _rows_to_text(list(csv.reader(io.StringIO(raw), delimiter=delim)))


def _ods(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("content.xml"))
    rows = []
    for row in root.iter(f"{_NS_TABLE}table-row"):
        rows.append(
            ["".join(c.itertext()).strip() for c in row if c.tag.endswith("table-cell")]
        )
    return _rows_to_text(rows)


def _xlsx(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in sst.iter(f"{_NS_SHEET}si")]
        sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet"))
        out: list[str] = []
        for name in sheets:
            root = ET.fromstring(zf.read(name))
            rows = []
            for row in root.iter(f"{_NS_SHEET}row"):
                cells = []
                for c in row.iter(f"{_NS_SHEET}c"):
                    v = c.findtext(f"{_NS_SHEET}v", default="")
                    if c.get("t") == "s" and v.isdigit():
                        v = shared[int(v)] if int(v) < len(shared) else ""
                    elif c.get("t") == "inlineStr":
                        v = "".join(c.itertext())
                    cells.append(v)
                rows.append(cells)
            out.append(_rows_to_text(rows))
    return "\n".join(out)


def _eml(path: Path) -> str:
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    # Nur Betreff und Text. Adressen und Absender bleiben draußen.
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body is not None else ""
    return f"Betreff: {msg.get('subject', '')}\n{text}"


def _ocr(path: Path) -> tuple[str, str]:
    if shutil.which("tesseract") is None:
        return "", "Bild ohne OCR übersprungen (tesseract fehlt)."
    res = subprocess.run(
        ["tesseract", str(path), "stdout", "-l", "deu"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return res.stdout, ""


def _read(path: Path) -> tuple[str, str]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _read_pdf(path), ""
    if suffix == ".docx":
        return _read_docx(path), ""
    if suffix in {".txt", ".md"}:
        return _read_text(path), ""
    if suffix == ".csv":
        return _csv(path), ""
    if suffix == ".ods":
        return _ods(path), ""
    if suffix == ".xlsx":
        return _xlsx(path), ""
    if suffix == ".eml":
        return _eml(path), ""
    return _ocr(path)


def extract_folder(root: Path, max_chars: int = 60_000) -> list[Doc]:
    """Liest alle unterstützten Dateien unterhalb von `root`, sortiert nach Pfad."""
    files = sorted(
        p
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix.lower() in SUPPORTED
        and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )
    docs: list[Doc] = []
    for i, path in enumerate(files, start=1):
        kind = path.suffix.lower().lstrip(".")
        label = f"Dokument {i}"
        try:
            text, note = _read(path)
        except Exception:  # noqa: BLE001 - defekte Datei nur melden, nicht abbrechen
            text, note = "", "Datei nicht lesbar, übersprungen."
        if len(text) > max_chars:
            text, note = text[:max_chars], f"Gekürzt auf {max_chars} Zeichen."
        docs.append(Doc(label=label, kind=kind, text=text, note=note))
    return docs
