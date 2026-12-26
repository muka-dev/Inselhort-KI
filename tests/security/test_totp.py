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


def test_bad_recovery_codes_lock_out_valid_one(enrolled):
    f, _, codes, _ = enrolled
    for _ in range(5):
        with pytest.raises(totp.TotpError):
            totp.use_recovery_code(f, "0000000000")
    with pytest.raises(totp.TotpError, match="Zu viele"):
        totp.use_recovery_code(f, codes[0])


def test_recovery_codes_not_stored_in_plaintext(enrolled):
    f, _, codes, _ = enrolled
    text = f.read_text(encoding="utf-8")
    assert all(c not in text for c in codes)


def test_invalid_input_is_rejected_cleanly(enrolled):
    f, _, _, now = enrolled
    for bad in ("", "   ", "ä€ö", "12 34"):
        with pytest.raises(totp.TotpError):
            totp.verify(f, bad, now=now + 60)


# --- Härtung (Task 5): Nebenläufigkeit, neutrale Hinweise, defektes Geheimnis ---


def test_not_enrolled_message_is_neutral_by_default(tmp_path):
    with pytest.raises(totp.TotpError) as exc:
        totp.verify(tmp_path / "none.json", "123456", now=1.0)
    assert "restricted-tools" not in str(exc.value)
    assert "nicht eingerichtet" in str(exc.value)


def test_not_enrolled_message_accepts_caller_hint(tmp_path):
    with pytest.raises(totp.TotpError, match="Mein Hinweis"):
        totp.verify(
            tmp_path / "none.json", "123456", now=1.0, setup_hint="Mein Hinweis."
        )


def test_corrupt_secret_becomes_totp_error(tmp_path):
    f = tmp_path / "t.json"
    totp.write_state(f, {"secret": "!!!kein-base32!!!", "confirmed": True})
    with pytest.raises(totp.TotpError):
        totp.verify(f, "123456", now=1_700_000_000.0)


def test_recovery_code_accepts_now_and_counts_toward_lockout(enrolled):
    f, secret, _, now = enrolled
    for _ in range(5):
        with pytest.raises(totp.TotpError):
            totp.use_recovery_code(f, "0000000000", now=now + 60)
    # Gesperrt: auch ein korrekter TOTP-Code wird abgewiesen
    with pytest.raises(totp.TotpError, match="Zu viele"):
        totp.verify(f, totp.totp_now(secret, now + 90), now=now + 90)


def test_failures_mix_totp_and_recovery_share_one_counter(enrolled):
    f, secret, codes, now = enrolled
    for _ in range(3):
        with pytest.raises(totp.TotpError):
            totp.verify(f, "000000", now=now + 60)
    for _ in range(2):
        with pytest.raises(totp.TotpError):
            totp.use_recovery_code(f, "0000000000", now=now + 60)
    with pytest.raises(totp.TotpError, match="Zu viele"):
        totp.use_recovery_code(f, codes[0], now=now + 61)


def test_concurrent_recovery_code_use_consumes_exactly_once(enrolled):
    import threading

    f, _, codes, now = enrolled
    results: list[bool] = []
    barrier = threading.Barrier(8)

    def worker():
        barrier.wait()
        try:
            totp.use_recovery_code(f, codes[0], now=now + 60)
            results.append(True)
        except totp.TotpError:
            results.append(False)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1


def test_concurrent_writes_use_unique_tmp_files(tmp_path):
    import threading

    f = tmp_path / "s.json"
    errors: list[BaseException] = []

    def worker(i):
        try:
            for _ in range(20):
                totp.write_state(f, {"i": i})
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert not list(tmp_path.glob("*.tmp"))
