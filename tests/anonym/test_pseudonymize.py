"""Pseudonymisierung: Platzhalter, Rückübersetzung, verschlüsselte Zuordnung."""

from __future__ import annotations

from pathlib import Path

import pytest

from openjarvis.anonym.pseudonymize import (
    MappingStore,
    Pseudonymizer,
    restore,
)

JOB = "0" * 32
IBAN = "DE89 3704 0044 0532 0130 00"
MAIL = "max@example-kanzlei.de"


def test_same_value_gets_same_placeholder() -> None:
    p = Pseudonymizer()
    out = p.pseudonymize(f"Mail an {MAIL}, nochmal {MAIL}.")
    assert out.text.count("[E-MAIL_1]") == 2
    assert MAIL not in out.text


def test_different_values_get_different_placeholders() -> None:
    p = Pseudonymizer()
    out = p.pseudonymize(f"{MAIL} und {IBAN}")
    assert "[E-MAIL_1]" in out.text
    assert "[IBAN_1]" in out.text
    assert MAIL not in out.text and IBAN not in out.text


def test_blocklist_terms_are_replaced_as_names() -> None:
    p = Pseudonymizer(terms=["Max Mustermann"])
    out = p.pseudonymize("Max Mustermann hat unterschrieben.")
    assert "Max Mustermann" not in out.text
    assert "[NAME_1]" in out.text


def test_counts_report_kinds() -> None:
    p = Pseudonymizer(terms=["Max Mustermann"])
    out = p.pseudonymize(f"Max Mustermann, {MAIL}, {IBAN}")
    assert out.counts == {"E-MAIL": 1, "IBAN": 1, "NAME": 1}


def test_restore_roundtrip() -> None:
    original = f"Kontakt: {MAIL}, Konto {IBAN}"
    p = Pseudonymizer()
    out = p.pseudonymize(original)
    assert restore(out.text, out.mapping) == original


def test_restore_ignores_unknown_placeholders() -> None:
    assert restore("[NAME_9] bleibt", {"[NAME_1]": "X"}) == "[NAME_9] bleibt"


def test_mapping_store_encrypts_at_rest(tmp_path: Path) -> None:
    store = MappingStore(tmp_path, key=b"k" * 32)
    mapping = {"[E-MAIL_1]": MAIL}
    store.save(JOB, mapping)
    raw = (tmp_path / f"{JOB}.bin").read_bytes()
    assert MAIL.encode() not in raw
    assert store.load(JOB) == mapping


def test_mapping_store_wrong_key_fails(tmp_path: Path) -> None:
    MappingStore(tmp_path, key=b"a" * 32).save(JOB, {"[NAME_1]": "X"})
    with pytest.raises(ValueError):
        MappingStore(tmp_path, key=b"b" * 32).load(JOB)


def test_mapping_store_unknown_id_raises(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        MappingStore(tmp_path, key=b"a" * 32).load("fehlt")


def test_mapping_store_delete(tmp_path: Path) -> None:
    store = MappingStore(tmp_path, key=b"a" * 32)
    store.save(JOB, {"[NAME_1]": "X"})
    store.delete(JOB)
    with pytest.raises(KeyError):
        store.load(JOB)
