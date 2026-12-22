"""Tests für die Plattenverschlüsselungs-Prüfung (Ebene 1)."""

from __future__ import annotations

import pytest

from openjarvis.security import disk_check
from openjarvis.security.disk_check import disk_encrypted


def _runner(mapping: dict[str, object]):
    """Baut einen Runner; Schlüssel = erstes Kommando-Wort."""

    def run(cmd: list[str]) -> str:
        res = mapping[cmd[0]]
        if isinstance(res, Exception):
            raise res
        if callable(res):
            return res(cmd)
        return res  # type: ignore[return-value]

    return run


def test_windows_protection_on():
    out = "Schutzstatus:    Schutz aktiviert\n"
    assert disk_encrypted("win32", _runner({"manage-bde": out})) is True


def test_windows_protection_on_english():
    out = "Protection Status:    Protection On\n"
    assert disk_encrypted("win32", _runner({"manage-bde": out})) is True


def test_windows_protection_off():
    out = "Schutzstatus:    Schutz deaktiviert\n"
    assert disk_encrypted("win32", _runner({"manage-bde": out})) is False


def test_windows_protection_off_english():
    out = "Protection Status:    Protection Off\n"
    assert disk_encrypted("win32", _runner({"manage-bde": out})) is False


def test_windows_access_denied_falls_back_to_powershell():
    r = _runner(
        {
            "manage-bde": PermissionError("Zugriff verweigert"),
            "powershell": "On\n",
        }
    )
    assert disk_encrypted("win32", r) is True
    r = _runner(
        {
            "manage-bde": PermissionError("Zugriff verweigert"),
            "powershell": "Off\n",
        }
    )
    assert disk_encrypted("win32", r) is False


def test_windows_both_fail_returns_none():
    r = _runner(
        {"manage-bde": OSError("x"), "powershell": OSError("y")}
    )
    assert disk_encrypted("win32", r) is None


def test_windows_unparseable_returns_none():
    runner = _runner({"manage-bde": "???", "powershell": ""})
    assert disk_encrypted("win32", runner) is None


def test_linux_crypt_found():
    def run(cmd: list[str]) -> str:
        if cmd[0] == "findmnt":
            return "/dev/mapper/root\n"
        if cmd[0] == "lsblk":
            return "crypt\nlvm\n"
        raise AssertionError(cmd)

    assert disk_encrypted("linux", run) is True


def test_linux_no_crypt_in_root_chain():
    def run(cmd: list[str]) -> str:
        if cmd[0] == "findmnt":
            return "/dev/sda2\n"
        return "part\ndisk\n"

    assert disk_encrypted("linux", run) is False


def test_linux_crypt_elsewhere_does_not_count():
    # Die Wurzel-Kette enthält kein crypt, ein anderes Gerät schon.
    calls: list[list[str]] = []

    def run(cmd: list[str]) -> str:
        calls.append(cmd)
        if cmd[0] == "findmnt":
            return "/dev/sda2\n"
        if "-s" in cmd:
            return "part\ndisk\n"
        return "disk\ncrypt\n"

    assert disk_encrypted("linux", run) is False


def test_linux_findmnt_fails_returns_none():
    r = _runner({"findmnt": OSError("nope"), "lsblk": "crypt\n"})
    assert disk_encrypted("linux", r) is None


def test_macos_filevault_on_and_off():
    assert disk_encrypted("darwin", _runner({"fdesetup": "FileVault is On.\n"})) is True
    off = _runner({"fdesetup": "FileVault is Off.\n"})
    assert disk_encrypted("darwin", off) is False


def test_unknown_platform_returns_none():
    assert disk_encrypted("plan9", _runner({})) is None


def test_runner_failure_returns_none():
    r = _runner({"fdesetup": RuntimeError("boom")})
    assert disk_encrypted("darwin", r) is None


def test_default_platform_uses_sys_platform(monkeypatch):
    monkeypatch.setattr(disk_check.sys, "platform", "darwin")
    assert disk_encrypted(None, _runner({"fdesetup": "FileVault is On."})) is True


def test_status_text():
    assert disk_check.status_text(True) == "aktiv"
    assert disk_check.status_text(False) == "inaktiv"
    assert disk_check.status_text(None) == "nicht feststellbar"


def test_enforce_treats_unknown_as_failure(capsys):
    with pytest.raises(SystemExit) as e:
        disk_check.enforce(False, require=True)
    assert e.value.code == 1
    assert disk_check.enforce(False, require=False)  # Warnung
    with pytest.raises(SystemExit) as e:
        disk_check.enforce(None, require=True)
    assert e.value.code == 1
    assert "allow_unknown_disk_encryption" in capsys.readouterr().err
    assert disk_check.enforce(None, require=False)  # Warnung
    assert disk_check.enforce(None, require=True, allow_unknown=True)  # Warnung
    with pytest.raises(SystemExit):  # die Ausnahme gilt nie für "unverschlüsselt"
        disk_check.enforce(False, require=True, allow_unknown=True)
    assert disk_check.enforce(True, require=True) is None


def test_config_default_off():
    from openjarvis.core.config import SecurityConfig

    assert SecurityConfig().require_disk_encryption is False
