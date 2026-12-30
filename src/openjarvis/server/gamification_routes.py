"""HTTP-Endpunkte für den Hortstand (/v1/gamification/*).

Die Anzeige ist lokal und abschaltbar. Punkte entstehen nur aus echten
Prüfungen: Passkeys, API-Schlüssel, Probe-Restore und Notfall-Übung.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from openjarvis.gamification import (
    GamificationStore,
    build_status,
    run_notfall_drill,
    run_restore_probe,
)

router = APIRouter(prefix="/v1/gamification", tags=["gamification"])


class _Settings(BaseModel):
    enabled: bool


def _store(request: Request) -> GamificationStore:
    store = getattr(request.app.state, "gamification", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Hortstand ist nicht verfügbar.")
    return store


def _facts(request: Request) -> Dict[str, bool]:
    passkeys = getattr(request.app.state, "passkeys", None)
    has_passkey = bool(
        passkeys is not None and passkeys.enabled and passkeys.store.all()
    )
    return {
        "passkey": has_passkey,
        "schluessel": bool(getattr(request.app.state, "api_key", "")),
    }


def _status(request: Request) -> Dict[str, Any]:
    store = _store(request)
    return build_status(_facts(request), store.probes(), store.enabled())


@router.get("")
async def gamification_status(request: Request) -> Dict[str, Any]:
    return _status(request)


@router.put("/settings")
async def gamification_settings(body: _Settings, request: Request) -> Dict[str, Any]:
    _store(request).set_enabled(body.enabled)
    return _status(request)


@router.post("/probes/restore")
async def gamification_restore_probe(request: Request) -> Dict[str, Any]:
    store = _store(request)
    result = run_restore_probe()
    store.record_probe("restore", result["ok"], result["duration_ms"])
    return _status(request)


@router.post("/drills/notfall")
async def gamification_notfall_drill(request: Request) -> Dict[str, Any]:
    store = _store(request)
    config_dir = store.path.parent
    passkeys = getattr(request.app.state, "passkeys", None)
    result = run_notfall_drill(config_dir, lambda: passkeys is not None)
    store.record_probe("notfall", result["ok"], result["duration_ms"])
    return _status(request)
