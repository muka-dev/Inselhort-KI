"""Konten (scrypt-Passwort) und Sitzungsspeicher für den Login (Ebene 3)."""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from openjarvis.security import accounts
from openjarvis.security.sessions import LoginThrottle, SessionStore

PW = "korrektes pferd 42 ü"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    return tmp_path


def test_set_and_check_password():
    accounts.set_password("anna", PW)
    assert accounts.check_password("anna", PW)
    assert not accounts.check_password("anna", PW + "x")


def test_minimum_length_is_twelve():
    with pytest.raises(accounts.AccountError, match="12"):
        accounts.set_password("anna", "elf-zeichen")
    accounts.set_password("anna", "zwölf-zeichen")


def test_password_not_stored_in_plaintext(_home):
    accounts.set_password("anna", PW)
    text = (_home / "accounts.json").read_text(encoding="utf-8")
    assert PW not in text
    data = json.loads(text)
    assert data["users"]["anna"]["n"] == 2**15


@pytest.mark.skipif(os.name == "nt", reason="POSIX-Rechte")
def test_accounts_file_mode_600(_home):
    accounts.set_password("anna", PW)
    assert (os.stat(_home / "accounts.json").st_mode & 0o777) == 0o600


def test_salt_is_random_per_user(_home):
    accounts.set_password("anna", PW)
    accounts.set_password("bert", PW)
    users = json.loads((_home / "accounts.json").read_text(encoding="utf-8"))["users"]
    assert users["anna"]["salt"] != users["bert"]["salt"]
    assert users["anna"]["hash"] != users["bert"]["hash"]


def test_unknown_user_still_burns_a_hash(monkeypatch):
    calls = []
    real = hashlib.scrypt

    def counting(*a, **kw):
        calls.append(1)
        return real(*a, **kw)

    monkeypatch.setattr(accounts.hashlib, "scrypt", counting)
    assert not accounts.check_password("niemand", PW)
    assert len(calls) == 1


def test_unicode_is_nfc_normalized():
    composed = "pässwort-lang-genug"
    decomposed = "pa\u0308sswort-lang-genug"
    accounts.set_password("anna", composed)
    assert accounts.check_password("anna", decomposed)


@pytest.mark.parametrize("bad", ["", "\ud800" * 14, "a" * 5000])
def test_bad_passwords_rejected_cleanly(bad):
    accounts.set_password("anna", PW)
    assert accounts.check_password("anna", bad) is False
    with pytest.raises(accounts.AccountError):
        accounts.set_password("bert", bad)


@pytest.mark.parametrize("name", ["", "../x", "A", "a b", "ü", "x" * 33, "a/b"])
def test_invalid_usernames(name):
    with pytest.raises(accounts.AccountError):
        accounts.set_password(name, PW)
    assert accounts.check_password(name, PW) is False


def test_create_user_refuses_existing():
    accounts.create_user("anna", PW)
    with pytest.raises(accounts.AccountError):
        accounts.create_user("anna", PW)
    assert accounts.user_exists("anna")
    assert not accounts.user_exists("bert")


# --- SessionStore ---


def test_session_token_valid_and_hashed():
    s = SessionStore()
    tok = s.create("anna", now=0)
    assert len(tok) >= 43
    assert s.valid(tok, now=1)
    assert tok not in repr(s.__dict__)
    assert hashlib.sha256(tok.encode()).hexdigest() in s._sessions


def test_session_idle_and_absolute_expiry():
    s = SessionStore()
    tok = s.create("anna", now=0)
    assert s.valid(tok, now=29 * 60)
    assert s.valid(tok, now=58 * 60)  # Leerlauf wurde zurückgesetzt
    assert not s.valid(tok, now=58 * 60 + 31 * 60)
    tok2 = s.create("anna", now=0)
    t = 0
    while t < 8 * 3600:
        t += 20 * 60
        if t < 8 * 3600:
            assert s.valid(tok2, now=t)
    assert not s.valid(tok2, now=8 * 3600 + 1)


def test_session_revoke_and_revoke_all():
    s = SessionStore()
    a1 = s.create("anna", now=0)
    a2 = s.create("anna", now=0)
    b = s.create("bert", now=0)
    s.revoke(a1)
    assert not s.valid(a1, now=1)
    s.revoke_all_for("anna")
    assert not s.valid(a2, now=1)
    assert s.valid(b, now=1)


@pytest.mark.parametrize("tok", ["", None, "x" * 10, "\ud800"])
def test_session_garbage_tokens(tok):
    assert not SessionStore().valid(tok, now=0)


def test_throttle_forgets_failures_older_than_window():
    t = LoginThrottle()
    for _ in range(4):
        t.fail("anna", now=0)
    t.fail("anna", now=1000)  # über 15 Minuten später: der alte Stand zählt nicht
    assert t.locked_for("anna", now=1000) == 0


def test_throttle_still_locks_within_window():
    t = LoginThrottle()
    for i in range(5):
        t.fail("anna", now=i * 10)
    assert t.locked_for("anna", now=50) > 0


def test_corrupt_accounts_file_is_never_overwritten(_home):
    path = _home / "accounts.json"
    path.write_text("{kaputt", encoding="utf-8")
    with pytest.raises(accounts.AccountError, match="beschädigt"):
        accounts.set_password("bert", PW)
    assert path.read_text(encoding="utf-8") == "{kaputt"
    assert accounts.check_password("bert", PW) is False


def test_throttle_locks_after_five():
    t = LoginThrottle()
    for _ in range(4):
        t.fail("anna", now=0)
        assert t.locked_for("anna", now=0) == 0
    t.fail("anna", now=0)
    assert t.locked_for("anna", now=10) == 290
    assert t.locked_for("anna", now=301) == 0
    assert t.locked_for("bert", now=10) == 0


def test_password_change_ends_only_that_users_sessions():
    accounts.set_password("anna", PW)
    store = SessionStore(epoch=accounts.session_epoch)
    old = store.create("anna", now=0)
    assert store.valid(old, now=1)

    accounts.set_password("anna", PW + " neu")  # z. B. aus dem CLI-Prozess

    assert not store.valid(old, now=1)
    new = store.create("anna", now=2)
    assert store.valid(new, now=3)


def test_2fa_setup_revokes_sessions():
    accounts.set_password("anna", PW)
    store = SessionStore(epoch=accounts.session_epoch)
    tok = store.create("anna", now=0)
    accounts.revoke_sessions("anna")
    assert not store.valid(tok, now=1)


def test_broken_accounts_file_fails_closed(tmp_path):
    accounts.set_password("anna", PW)
    store = SessionStore(epoch=accounts.session_epoch)
    tok = store.create("anna", now=0)
    (tmp_path / "accounts.json").write_text("{kaputt", encoding="utf-8")
    assert accounts.session_epoch("anna") is None
    assert not store.valid(tok, now=1)


def test_has_users_and_check_username():
    assert accounts.has_users() is False
    accounts.set_password("anna", PW)
    assert accounts.has_users() is True
    with pytest.raises(accounts.AccountError):
        accounts.check_username("Ungültig Name")
