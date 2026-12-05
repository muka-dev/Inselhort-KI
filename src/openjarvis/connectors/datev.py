"""DATEV-Exporte lesen (nur lesend, ohne DATEV-Schnittstelle).

Erkennt im Ordner-Connector:

- **DATEV-Format (EXTF/DTVF)**: Header-Zeile, Spaltenzeile, Semikolon, meist CP1252
  (Buchungsstapel, Debitoren/Kreditoren, Kontenbeschriftungen usw.)
- **GoBD-Datenträgerüberlassung** (``index.xml`` nach GDPdU/Beschreibungsstandard
  mit zugehörigen Tabellendateien)

Beides wird in lesbaren Text überführt: eine Kopfzeile mit Mandant, Zeitraum und
Art des Exports, danach eine Zeile je Datensatz mit ``Spalte: Wert``. Leere Felder
entfallen. Hinweis: ein reiner Datei-Import, keine DATEV-Zertifizierung.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from xml.etree import ElementTree

_CATEGORIES = {
    "16": "Debitoren/Kreditoren",
    "20": "Kontenbeschriftungen",
    "21": "Buchungsstapel",
    "44": "Zahlungsbedingungen",
    "46": "Diverse Adressen",
    "48": "Anlagen-Buchungen",
}
_MARKERS = ("EXTF", "DTVF")


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def is_extf(path: Path) -> bool:
    """True, wenn die Datei mit einem DATEV-Format-Header beginnt."""
    try:
        with path.open("rb") as fh:
            head = fh.read(16).lstrip(b"\xef\xbb\xbf")
    except OSError:
        return False
    return head.lstrip(b'"')[:4] in (m.encode() for m in _MARKERS)


def _rows(text: str, delimiter: str, quote: Optional[str] = '"') -> List[List[str]]:
    reader = csv.reader(
        io.StringIO(text, newline=""),
        delimiter=delimiter,
        quotechar=quote or '"',
        quoting=csv.QUOTE_MINIMAL if quote else csv.QUOTE_NONE,
    )
    return [r for r in reader if r]


def _render(columns: List[str], rows: List[List[str]]) -> List[str]:
    lines = []
    for row in rows:
        parts = []
        for i, val in enumerate(row):
            val = val.strip()
            if val:
                name = columns[i] if i < len(columns) else ""
                name = name or f"Spalte {i + 1}"
                parts.append(f"{name}: {val}")
        if parts:
            lines.append(" | ".join(parts))
    return lines


def _fmt_date(d: str) -> str:
    d = d.strip()
    return f"{d[6:8]}.{d[4:6]}.{d[0:4]}" if len(d) >= 8 and d[:8].isdigit() else d


def parse_extf(path: Path) -> Tuple[str, str, Dict[str, str]]:
    """EXTF/DTVF-Datei -> (Titel, Text, Metadaten)."""
    rows = _rows(_decode(path.read_bytes()), ";")
    if len(rows) < 2:
        raise ValueError("kein DATEV-Format")
    head = rows[0] + [""] * 17
    kind = _CATEGORIES.get(head[2].strip(), f"Kategorie {head[2].strip()}")
    meta = {
        "datev_format": head[0].strip(),
        "datev_kategorie": kind,
        "berater": head[10].strip(),
        "mandant": head[11].strip(),
        "von": _fmt_date(head[14]),
        "bis": _fmt_date(head[15]),
        "bezeichnung": head[16].strip(),
    }
    title = f"DATEV {kind}"
    if meta["bezeichnung"]:
        title += f" {meta['bezeichnung']}"
    summary = [
        f"DATEV-Export: {kind} ({head[3].strip()})",
        f"Berater {meta['berater']}, Mandant {meta['mandant']}",
    ]
    if meta["von"] or meta["bis"]:
        summary.append(f"Zeitraum {meta['von']} bis {meta['bis']}")
    body = _render([c.strip() for c in rows[1]], rows[2:])
    text = "\n".join(summary + [""] + body)
    return title, text, meta


def gobd_tables(index_xml: Path) -> List[Tuple[str, Path, dict]]:
    """index.xml (GDPdU) -> [(Tabellenname, Datei, Parser-Optionen)]; sonst []."""
    try:
        root = ElementTree.fromstring(index_xml.read_bytes())
    except (ElementTree.ParseError, OSError):
        return []
    if root.tag.split("}")[-1] != "DataSet":
        return []
    out = []
    for table in root.iter("Table"):
        url = (table.findtext("URL") or "").strip()
        if not url or "/" in url or "\\" in url:  # nur Dateien im selben Ordner
            continue
        var = table.find("VariableLength")
        if var is None:
            continue  # Festlängen-Tabellen werden nicht gelesen
        # Reihenfolge laut Beschreibung beibehalten
        cols = [
            (c.findtext("Name") or "").strip()
            for c in var
            if c.tag in ("VariableColumn", "VariablePrimaryKey")
        ]
        opts = {
            "delimiter": var.findtext("ColumnDelimiter") or ";",
            "quote": var.findtext("TextEncapsulator") or None,
            "utf8": table.find("UTF8") is not None,
            "columns": cols,
            "skip": 1 if table.find("Range/From") is not None else 0,
        }
        name = (table.findtext("Name") or url).strip()
        out.append((name, index_xml.parent / url, opts))
    return out


def parse_gobd_table(
    name: str, path: Path, opts: dict
) -> Tuple[str, str, Dict[str, str]]:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace") if opts["utf8"] else _decode(raw)
    rows = _rows(text, opts["delimiter"], opts["quote"])
    rows = rows[int(opts.get("skip", 0)) :]
    body = _render(opts["columns"], rows)
    summary = [f"GoBD-Export, Tabelle {name} ({path.name})", ""]
    meta = {"datev_format": "GoBD", "tabelle": name}
    return f"GoBD {name}", "\n".join(summary + body), meta
