"""HTTP-Routen für die Anonymisierung. Zuordnungen bleiben lokal und verschlüsselt."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from openjarvis.anonym.pseudonymize import (
    MappingStore,
    Pseudonymizer,
    load_or_create_key,
    new_job_id,
    restore,
)
from openjarvis.core.config import DEFAULT_CONFIG_DIR

MAX_TEXT = 200_000


class AnonymizeIn(BaseModel):
    text: str = Field(max_length=MAX_TEXT)
    terms: list[str] = Field(default_factory=list, max_length=500)


class RestoreIn(BaseModel):
    text: str = Field(max_length=MAX_TEXT)


def create_anonym_router(
    data_dir: Path | None = None, key: bytes | None = None
) -> APIRouter:
    base = data_dir or Path(DEFAULT_CONFIG_DIR) / "anonym"
    store = MappingStore(base, key or load_or_create_key(base / "key.bin"))
    router = APIRouter(prefix="/v1/anonymize", tags=["anonymize"])

    @router.post("")
    def anonymize(body: AnonymizeIn) -> dict:
        result = Pseudonymizer(terms=body.terms).pseudonymize(body.text)
        job_id = new_job_id()
        store.save(job_id, result.mapping)
        return {
            "id": job_id,
            "text": result.text,
            "counts": result.counts,
            "review_required": True,
        }

    @router.post("/{job_id}/restore")
    def restore_text(job_id: str, body: RestoreIn) -> dict:
        try:
            mapping = store.load(job_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Unbekannte Anonymisierung")
        return {"text": restore(body.text, mapping)}

    @router.delete("/{job_id}")
    def delete(job_id: str) -> dict:
        try:
            store.delete(job_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Unbekannte Anonymisierung")
        return {"deleted": True}

    return router
