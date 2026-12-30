"""Pseudonymisierung: Treffer werden durch stabile Platzhalter ersetzt.

Erkennung über die Muster und die Blockliste aus openjarvis.nda.check. Namen werden nur
über die Blockliste erkannt, nicht automatisch. Die Zuordnung Platzhalter -> Original
wird nur verschlüsselt auf der Platte abgelegt (MappingStore).
"""

from __future__ import annotations

import json
import os
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from openjarvis.nda.check import check

LABELS = {
    "mail": "E-MAIL",
    "iban": "IBAN",
    "domain": "DOMAIN",
    "telefon": "TELEFON",
    "adresse": "ADRESSE",
    "kennung": "KENNUNG",
    "ip": "IP",
    "blockliste": "NAME",
}

_TOKEN = re.compile(r"\[[A-ZÄÖÜ-]+_\d+\]")
_JOB_ID = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True)
class Pseudonymized:
    text: str
    mapping: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)


class Pseudonymizer:
    def __init__(self, terms: Iterable[str] = ()) -> None:
        self._terms = list(terms)

    def pseudonymize(self, text: str) -> Pseudonymized:
        spans = _merged_spans(check(text, self._terms))
        out: list[str] = []
        pos = 0
        token_for: dict[tuple[str, str], str] = {}
        counter: dict[str, int] = defaultdict(int)
        mapping: dict[str, str] = {}
        for start, end, kind in spans:
            value = text[start:end]
            label = LABELS.get(kind, "PERSONAL")
            key = (label, value)
            if key not in token_for:
                counter[label] += 1
                token = f"[{label}_{counter[label]}]"
                token_for[key] = token
                mapping[token] = value
            out.append(text[pos:start])
            out.append(token_for[key])
            pos = end
        out.append(text[pos:])
        counts = {label: n for label, n in counter.items()}
        return Pseudonymized("".join(out), mapping, counts)


def _merged_spans(findings) -> list[tuple[int, int, str]]:
    """Überlappende Treffer zusammenfassen. Der früheste Treffer bestimmt die Art."""
    ordered = sorted(findings, key=lambda f: (f.start, -f.end))
    merged: list[list] = []
    for f in ordered:
        if merged and f.start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], f.end)
        else:
            merged.append([f.start, f.end, f.kind])
    return [(s, e, k) for s, e, k in merged]


def restore(text: str, mapping: dict[str, str]) -> str:
    """Setzt Platzhalter wieder durch die Originalwerte. Unbekannte bleiben stehen."""
    return _TOKEN.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)


def load_or_create_key(path: Path) -> bytes:
    """32-Byte-Schlüssel für die Zuordnungstabelle, nur für den Besitzer lesbar."""
    if path.exists():
        return path.read_bytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = os.urandom(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)
    return key


class MappingStore:
    """Zuordnungen je Auftrag, AES-GCM-verschlüsselt, eine Datei je Auftrag."""

    def __init__(self, directory: Path, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("Schlüssel muss 32 Byte lang sein")
        self._dir = directory
        self._aead = AESGCM(key)

    def _path(self, job_id: str) -> Path:
        if not _JOB_ID.match(job_id):
            raise KeyError(job_id)
        return self._dir / f"{job_id}.bin"

    def save(self, job_id: str, mapping: dict[str, str]) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        nonce = os.urandom(12)
        data = json.dumps(mapping, ensure_ascii=False).encode("utf-8")
        self._path(job_id).write_bytes(nonce + self._aead.encrypt(nonce, data, None))

    def load(self, job_id: str) -> dict[str, str]:
        path = self._path(job_id)
        if not path.exists():
            raise KeyError(job_id)
        blob = path.read_bytes()
        try:
            data = self._aead.decrypt(blob[:12], blob[12:], None)
        except InvalidTag as exc:
            raise ValueError("Zuordnung nicht lesbar (falscher Schlüssel?)") from exc
        return json.loads(data.decode("utf-8"))

    def delete(self, job_id: str) -> None:
        path = self._path(job_id)
        if not path.exists():
            raise KeyError(job_id)
        path.unlink()


def new_job_id() -> str:
    return uuid.uuid4().hex
