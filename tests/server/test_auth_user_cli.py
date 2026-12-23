"""CLI ``jarvis auth-user``."""

from __future__ import annotations

from click.testing import CliRunner

from openjarvis.cli.auth_user_cmd import auth_user
from openjarvis.security import accounts, totp

PW = "korrektes pferd 42 ü"


def test_create_then_set_password_then_setup_2fa(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    r = CliRunner()
    out = r.invoke(auth_user, ["create", "anna"], input=f"{PW}\n{PW}\n")
    assert out.exit_code == 0, out.output
    assert accounts.check_password("anna", PW)
    assert PW not in out.output

    new = "ein ganz anderes passwort"
    out = r.invoke(auth_user, ["set-password", "anna"], input=f"{new}\n{new}\n")
    assert out.exit_code == 0, out.output
    assert accounts.check_password("anna", new)

    out = r.invoke(auth_user, ["create", "anna"], input=f"{PW}\n{PW}\n")
    assert out.exit_code != 0


def test_mismatched_confirmation_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    out = CliRunner().invoke(auth_user, ["create", "anna"], input=f"{PW}\nandere\n")
    assert out.exit_code != 0
    assert not accounts.user_exists("anna")


def test_setup_2fa_prints_secret_then_recovery_codes(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    accounts.set_password("anna", PW)
    # Code für das noch unbekannte Geheimnis: aus der Zustandsdatei lesen
    import re

    real_prompt = __import__("click").prompt

    def fake_prompt(text, **kw):
        state = totp.read_state(tmp_path / "totp-anna.json")
        return totp.totp_now(state["secret"])

    monkeypatch.setattr("openjarvis.cli.auth_user_cmd.click.prompt", fake_prompt)
    out = CliRunner().invoke(auth_user, ["setup-2fa", "anna"])
    assert out.exit_code == 0, out.output
    assert "otpauth://" in out.output
    assert "Wiederherstellungscodes" in out.output
    assert len(re.findall(r"^\s+[0-9a-f]{10}$", out.output, re.M)) == 10
    assert real_prompt


def test_setup_2fa_unknown_user_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    out = CliRunner().invoke(auth_user, ["setup-2fa", "niemand"])
    assert out.exit_code != 0
