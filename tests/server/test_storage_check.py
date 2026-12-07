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


def test_good_volume_passes_all_checks():
    res = check_luks(parse_luks_dump(GOOD))
    assert res["status"] == "ok"
    assert all(c["ok"] for c in res["checks"])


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
