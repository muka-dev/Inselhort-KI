"""Cloud models are opt-in: off by default, no cloud calls and no cloud entries
in the model picker until the user enables them and a provider key is set."""

from __future__ import annotations

import pytest

from openjarvis.server import cloud_optin, cloud_router, routes


class _PlainEngine:
    """Minimal engine without wrapper layers or an ``is_cloud`` flag."""


@pytest.fixture
def optin_home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    return tmp_path


def test_default_is_off(optin_home):
    assert cloud_optin.cloud_enabled() is False


def test_optin_roundtrip_persists(optin_home):
    cloud_optin.set_cloud_enabled(True)
    assert cloud_optin.cloud_enabled() is True
    cloud_optin.set_cloud_enabled(False)
    assert cloud_optin.cloud_enabled() is False


def test_corrupt_optin_file_counts_as_off(optin_home):
    (optin_home / "cloud-optin.json").write_text("{not json", encoding="utf-8")
    assert cloud_optin.cloud_enabled() is False


@pytest.mark.asyncio
async def test_stream_cloud_refuses_when_off(optin_home):
    with pytest.raises(PermissionError):
        async for _ in cloud_router.stream_cloud("gpt-4o", []):
            pass


def test_has_cloud_key_checks_provider_key(optin_home, monkeypatch):
    assert cloud_router.has_cloud_key("gpt-4o") is False
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert cloud_router.has_cloud_key("gpt-4o") is True
    assert cloud_router.has_cloud_key("claude-haiku-4.5") is False


def test_cloud_model_hidden_from_picker_when_off(optin_home, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert (
        routes._is_listable_local_model(_PlainEngine(), "gpt-4o", known_models=set())
        is False
    )


def test_cloud_model_listed_only_when_on_and_keyed(optin_home, monkeypatch):
    cloud_optin.set_cloud_enabled(True)
    assert (
        routes._is_listable_local_model(_PlainEngine(), "gpt-4o", known_models=set())
        is False
    )  # no key yet
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert (
        routes._is_listable_local_model(_PlainEngine(), "gpt-4o", known_models=set())
        is True
    )
