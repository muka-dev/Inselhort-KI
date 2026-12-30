"""Regression: `ih start` (desktop extra) imports app.py, which imports the passkey
routes and therefore python-webauthn. The desktop extra must pull it in, otherwise
the server fails at start with ModuleNotFoundError: No module named 'webauthn'."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _extra(name: str) -> list[str]:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    return data["project"]["optional-dependencies"][name]


@pytest.mark.parametrize("extra", ["desktop", "server"])
def test_webauthn_is_in_extra(extra: str) -> None:
    deps = _extra(extra)
    assert any(d.split(">")[0].split("=")[0].strip() == "webauthn" for d in deps), (
        f"webauthn fehlt im Extra '{extra}'"
    )
