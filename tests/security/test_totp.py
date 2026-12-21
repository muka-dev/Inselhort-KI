"""Gemeinsames TOTP-Modul: Prüfung, Sperre, Wiederherstellungscodes."""

from __future__ import annotations

import pytest

from openjarvis.security import totp


@pytest.fixture
def enrolled(tmp_path):
    f = tmp_path / "t.json"
    now = 1_700_000_000.0
    secret, _ = totp.begin_setup(f, "tester")
    codes = totp.confirm_setup(f, totp.totp_now(secret, now), now=now)
    return f, secret, codes, now


def test_verify_accepts_current_code(enrolled):
    f, secret, _, now = enrolled
    later = now + 60
    totp.verify(f, totp.totp_now(secret, later), now=later)


def test_verify_rejects_reuse_of_same_step(enrolled):
    f, secret, _, now = enrolled
    later = now + 60
    code = totp.totp_now(secret, later)
    totp.verify(f, code, now=later)
    with pytest.raises(totp.TotpError):
        totp.verify(f, code, now=later)


def test_five_failures_lock_for_300_seconds(enrolled):
    f, secret, _, now = enrolled
    for _ in range(5):
        with pytest.raises(totp.TotpError):
            totp.verify(f, "000000", now=now + 60)
    with pytest.raises(totp.TotpError, match="Zu viele"):
        totp.verify(f, totp.totp_now(secret, now + 120), now=now + 120)
    later = now + 60 + 301
    totp.verify(f, totp.totp_now(secret, later), now=later)


def test_confirm_setup_returns_ten_recovery_codes(enrolled):
    _, _, codes, _ = enrolled
    assert len(codes) == 10
    assert len(set(codes)) == 10
    assert all(len(c) == 10 for c in codes)


def test_recovery_code_works_once(enrolled):
    f, _, codes, _ = enrolled
    totp.use_recovery_code(f, codes[0])
    with pytest.raises(totp.TotpError):
        totp.use_recovery_code(f, codes[0])
    totp.use_recovery_code(f, codes[1])


def test_recovery_codes_not_stored_in_plaintext(enrolled):
    f, _, codes, _ = enrolled
    text = f.read_text(encoding="utf-8")
    assert all(c not in text for c in codes)


def test_invalid_input_is_rejected_cleanly(enrolled):
    f, _, _, now = enrolled
    for bad in ("", "   ", "ä€ö", "12 34"):
        with pytest.raises(totp.TotpError):
            totp.verify(f, bad, now=now + 60)
