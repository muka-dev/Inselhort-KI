"""Tests für die Einrichtungs-Endpunkte (/v1/setup)."""

from __future__ import annotations

from openjarvis.server.setup_wizard_routes import _set_toml_key, build_model_options


def test_model_options_small_box_prefers_small_models():
    opts = build_model_options(5.0)
    assert [o["family"] for o in opts] == ["Qwen", "Mistral"]
    assert opts[0]["recommended"] and opts[0]["id"] == "qwen3.5:2b"
    assert opts[1]["id"] == "ministral-3:3b"


def test_model_options_flag_models_that_do_not_fit():
    opts = build_model_options(3.5)
    assert opts[1]["fits"] is False  # Mistral 3B (3 GB x 1.3) passt nicht in 3,5 GB
    big = build_model_options(40.0)
    assert big[1]["id"] == "ministral-3:8b" and all(o["fits"] for o in big)


def test_set_toml_key_replaces_and_creates():
    t = '[intelligence]\ndefault_model = "a"\nother = 1\n\n[x]\ny = 2\n'
    out = _set_toml_key(t, "intelligence", "default_model", "b")
    assert 'default_model = "b"' in out and "other = 1" in out and "[x]" in out
    out2 = _set_toml_key(t, "tools.storage", "default_backend", "sqlite")
    assert "[tools.storage]\ndefault_backend = \"sqlite\"" in out2
    out3 = _set_toml_key("[intelligence]\n", "intelligence", "default_model", "m")
    assert 'default_model = "m"' in out3
