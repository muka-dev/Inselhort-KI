"""Tests für den lesenden LUKS-Check (ohne Hardware)."""

from __future__ import annotations

from openjarvis.server.storage_check import check_luks, parse_luks_dump, storage_status

GOOD = """LUKS header information
Version:        2
Keyslots:
  0: luks2
  1: luks2
Tokens:
  0: systemd-fido2
Cipher:     aes
Cipher mode:  xts-plain64
Cipher key: 512 bits
"""

WEAK = """LUKS header information
Version:        2
Keyslots:
  0: luks2
Tokens:
Cipher:     aes
Cipher mode:  cbc-essiv:sha256
Cipher key: 256 bits
"""


FIDO2_ONLY = """LUKS header information
Version:        2
Keyslots:
  0: luks2
Tokens:
  0: systemd-fido2
Cipher:     aes
Cipher mode:  xts-plain64
Cipher key: 512 bits
"""

NO_FIDO2_TWO_SLOTS = """LUKS header information
Version:        2
Keyslots:
  0: luks2
  1: luks2
Tokens:
Cipher:     aes
Cipher mode:  xts-plain64
Cipher key: 512 bits
"""


def test_good_volume_passes_all_checks():
    res = check_luks(parse_luks_dump(GOOD))
    assert res["status"] == "ok"
    assert all(c["ok"] for c in res["checks"])


def test_status_fields_report_fido2_and_two_slots():
    res = check_luks(parse_luks_dump(GOOD))
    assert res["fido2_registered"] is True
    assert res["slot_count"] == 2
    assert res["has_two_slots"] is True


def test_fido2_without_recovery_slot_is_one_slot_and_not_enough():
    res = check_luks(parse_luks_dump(FIDO2_ONLY))
    assert res["fido2_registered"] is True
    assert res["slot_count"] == 1
    assert res["has_two_slots"] is False
    failed = {c["key"] for c in res["checks"] if not c["ok"]}
    assert failed == {"slots"}


def test_two_slots_without_fido2_is_reported_as_missing_token():
    res = check_luks(parse_luks_dump(NO_FIDO2_TWO_SLOTS))
    assert res["fido2_registered"] is False
    assert res["slot_count"] == 2
    assert res["has_two_slots"] is True
    failed = {c["key"] for c in res["checks"] if not c["ok"]}
    assert failed == {"fido2"}


def test_storage_status_reads_mocked_cryptsetup_output(monkeypatch):
    calls = []

    class Done:
        returncode = 0
        stdout = FIDO2_ONLY

    def fake_run(args, **kwargs):
        calls.append(args)
        return Done()

    monkeypatch.setattr("openjarvis.server.storage_check.subprocess.run", fake_run)
    res = storage_status("/dev/sda3")
    assert calls == [["cryptsetup", "luksDump", "/dev/sda3"]]
    assert res["fido2_registered"] is True
    assert res["slot_count"] == 1
    assert res["has_two_slots"] is False


def test_weak_volume_fails_and_names_failed_checks():
    res = check_luks(parse_luks_dump(WEAK))
    assert res["status"] == "fehler"
    failed = {c["key"] for c in res["checks"] if not c["ok"]}
    assert failed == {"cipher", "key_bits", "fido2", "slots"}


def test_unconfigured_device_reports_without_running_anything():
    assert storage_status("")["status"] == "nicht_konfiguriert"


def test_invalid_device_name_is_rejected_before_any_command():
    res = storage_status("/dev/sda; rm -rf /")
    assert res["status"] == "fehler"
