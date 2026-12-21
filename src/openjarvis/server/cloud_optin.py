"""Opt-in switch for cloud models.

Cloud models send prompts to external providers, so they stay off until the
user explicitly enables them. The flag is stored in the config directory and
read on every call, so a change takes effect without a restart.
"""

from __future__ import annotations

import json
from pathlib import Path

from openjarvis.core.paths import get_config_dir


def _optin_file() -> Path:
    return get_config_dir() / "cloud-optin.json"


def _egress_permits(host: str | None) -> bool:
    from openjarvis.security import egress

    if not (egress.block_egress_configured() or egress.guard_installed()):
        return True
    return egress.host_allowed(host) if host else egress.any_allowed()


def cloud_enabled(host: str | None = None) -> bool:
    """Return True only if the user has explicitly opted in. Default: False.

    Ist ``[security] block_egress`` aktiv, muss zusätzlich eine Netzfreigabe
    bestehen (für ``host``, sonst für irgendein Ziel). Sonst unverändert.
    """
    if not _egress_permits(host):
        return False
    path = _optin_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return data.get("enabled") is True


def set_cloud_enabled(enabled: bool) -> None:
    """Persist the opt-in flag."""
    path = _optin_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"enabled": bool(enabled)}), encoding="utf-8")
