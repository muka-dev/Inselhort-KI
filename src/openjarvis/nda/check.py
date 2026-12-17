# ruff: noqa: E501  (Prompt und Regex-Muster bleiben lesbar am Stück)
"""Lokaler Anonymisierungs-Check. Grundlage der Prüfzeile, nicht das Modell.

Erkennt Muster (Mail, IBAN, Telefon, Domain, Adresse, USt-/Steuer-/HR-Nummer, IP) und
Begriffe aus einer lokalen Blockliste (Namen, Firmennamen). Namen ohne Blockliste erkennt
der Check nicht. Das ist eine bekannte Grenze und steht so im Prüfbericht.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

REDACTED = "[entfernt: personenbezogen]"


@dataclass(frozen=True)
class Finding:
    kind: str
    start: int
    end: int


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("mail", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")),
    (
        "iban",
        re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,8}(?: ?[A-Z0-9]{1,3})?\b"),
    ),
    (
        "domain",
        re.compile(
            r"(?:https?://|www\.)\S+|\b[A-Za-z0-9-]+\.(?:de|com|net|org|eu|io|info|biz|ch|at)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "telefon",
        re.compile(
            r"(?:\+|00)\d{1,3}[ /()-]*\d[\d /()-]{5,}\d|\b0\d{2,5}[ /-]\d[\d /-]{4,}\d"
        ),
    ),
    (
        "adresse",
        re.compile(
            r"\b\d{5} [A-ZÄÖÜ][\wäöüß-]+"
            r"|\b[A-ZÄÖÜ][\wäöüß-]*(?i:straße|strasse|str\.|weg|gasse|platz|allee|ring) ?\d+[a-zA-Z]?\b"
        ),
    ),
    ("kennung", re.compile(r"\bDE ?\d{9}\b|\b\d{2,3}/\d{3}/\d{4,5}\b|\bH[RN]B ?\d+\b")),
    ("ip", re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")),
]


def blocklist_pattern(terms: Iterable[str]) -> re.Pattern[str] | None:
    cleaned = sorted({t.strip() for t in terms if t.strip()}, key=len, reverse=True)
    if not cleaned:
        return None
    alt = "|".join(re.escape(t) for t in cleaned)
    return re.compile(rf"(?<!\w)(?:{alt})(?!\w)", re.IGNORECASE)


def check(text: str, terms: Iterable[str] = ()) -> list[Finding]:
    found: list[Finding] = []
    for kind, pat in _PATTERNS:
        found += [Finding(kind, m.start(), m.end()) for m in pat.finditer(text)]
    block = blocklist_pattern(terms)
    if block is not None:
        found += [
            Finding("blockliste", m.start(), m.end()) for m in block.finditer(text)
        ]
    return found


def redact(text: str, findings: list[Finding]) -> str:
    """Ersetzt alle Treffer. Überlappende Spannen werden zusammengefasst."""
    spans = sorted((f.start, f.end) for f in findings)
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    out, pos = [], 0
    for start, end in merged:
        out.append(text[pos:start])
        out.append(REDACTED)
        pos = end
    out.append(text[pos:])
    return "".join(out)
