# ruff: noqa: E501
"""Tests für den NDA-Workflow. Nur synthetische Beispieldaten, kein Netzwerk."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from openjarvis.nda.check import REDACTED, check, redact
from openjarvis.nda.extract import extract_folder
from openjarvis.nda.pipeline import _require_local, analyze

# Synthetische Werte, keine echten Daten.
MAIL = "info@beispiel-firma.de"
IBAN = "DE89 3704 0044 0532 0130 00"
PHONE = "+49 911 1234567"
ADDR = "Musterweg 12, 90000 Musterstadt"
NAME = "Max Mustermann"


def _ods(path: Path, rows: list[list[str]]) -> None:
    cells = "".join(
        "<table:table-row>"
        + "".join(
            f"<table:table-cell><text:p>{v}</text:p></table:table-cell>" for v in row
        )
        + "</table:table-row>"
        for row in rows
    )
    xml = (
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        f"<office:body><table:table>{cells}</table:table></office:body></office:document-content>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("content.xml", xml)


def _xlsx(path: Path, values: list[str]) -> None:
    sst = "".join(f"<si><t>{v}</t></si>" for v in values)
    sheet = "".join(
        f'<row><c r="A{i}" t="s"><v>{i}</v></c></row>' for i in range(len(values))
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{sst}</sst>',
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{sheet}</sheetData></worksheet>",
        )


def test_check_finds_patterns_and_blocklist():
    text = (
        f"Mail {MAIL}, IBAN {IBAN}, Tel {PHONE}, {ADDR}, {NAME}, www.beispiel-firma.de"
    )
    kinds = {f.kind for f in check(text, terms=[NAME])}
    assert {"mail", "iban", "telefon", "adresse", "blockliste", "domain"} <= kinds


def test_check_ignores_plain_figures():
    assert check("Umsatz 1.000 € im Jahr 2026, Anteil 42 %.") == []


def test_redact_merges_overlaps_and_leaves_clean():
    text = f"Kontakt {MAIL} hier"
    out = redact(text, check(text))
    assert out == f"Kontakt {REDACTED} hier"
    assert check(out) == []


def test_extract_csv_ods_xlsx_eml_without_filenames(tmp_path: Path):
    (tmp_path / f"{NAME}.csv").write_text("Jahr;Umsatz\n2025;100\n", encoding="utf-8")
    _ods(tmp_path / "kennzahlen.ods", [["Kanal", "Anteil"], ["Werbung", "60"]])
    _xlsx(tmp_path / "kosten.xlsx", ["Kostenblock", "Miete"])
    (tmp_path / "mail.eml").write_text(
        f"From: {MAIL}\nSubject: Zahlen\nContent-Type: text/plain; charset=utf-8\n\nMiete läuft bis 2028.\n",
        encoding="utf-8",
    )
    docs = extract_folder(tmp_path)
    assert [d.label for d in docs] == [f"Dokument {i}" for i in range(1, 5)]
    joined = " ".join(d.text for d in docs)
    assert "2025 | 100" in joined
    assert "Werbung | 60" in joined
    assert "Miete" in joined
    assert "Miete läuft bis 2028" in joined
    assert MAIL not in joined  # Absender-Header bleibt draußen
    assert NAME not in joined  # Dateiname taucht nie auf


def test_analyze_clean_output_gets_ja(tmp_path: Path):
    (tmp_path / "a.csv").write_text("Umsatz;100\n", encoding="utf-8")
    res = analyze(tmp_path, generate=lambda _p: "## Trends\nUmsatz stabil.\n")
    assert res.clean
    assert (
        "Enthält keine personenbezogenen oder identifizierenden Daten: ja" in res.text
    )
    assert "NICHT WEITERGEBEN" not in res.text


def test_analyze_leaky_output_is_redacted_and_marked(tmp_path: Path):
    (tmp_path / "a.csv").write_text("Umsatz;100\n", encoding="utf-8")
    leaky = f"## Risiken\nKontakt {NAME} unter {MAIL}, Konto {IBAN}.\n"
    res = analyze(tmp_path, generate=lambda _p: leaky, terms=[NAME])
    assert res.clean  # Redaktion entfernt alles, Prüfzeile bleibt ja
    assert NAME not in res.text and MAIL not in res.text and IBAN not in res.text
    assert REDACTED in res.text
    assert res.found >= 3


def test_analyze_fails_closed_when_recheck_finds_something(tmp_path: Path, monkeypatch):
    import openjarvis.nda.pipeline as pipeline

    monkeypatch.setattr(
        pipeline, "redact", lambda text, findings: text
    )  # Redaktion kaputt
    (tmp_path / "a.csv").write_text("x;1\n", encoding="utf-8")
    res = analyze(tmp_path, generate=lambda _p: f"Mail {MAIL}")
    assert not res.clean
    assert res.text.startswith("NICHT WEITERGEBEN")
    assert "personenbezogenen oder identifizierenden Daten: nein" in res.text


def test_local_only_endpoint():
    _require_local("http://localhost:11434")
    _require_local("http://192.168.1.20:11434")
    _require_local("http://ollama:11434")  # Docker-Dienstname im internen Netz
    with pytest.raises(ValueError):
        _require_local("https://api.example.com")
    with pytest.raises(ValueError):
        _require_local("http://8.8.8.8:11434")
