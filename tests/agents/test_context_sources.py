"""Chat-Kontext verlangt Quellenangaben."""

from __future__ import annotations

from openjarvis.tools.storage._stubs import RetrievalResult
from openjarvis.tools.storage.context import build_context_message


def test_prompt_requires_source_citation():
    msg = build_context_message(
        [RetrievalResult(content="Batterien lagern", score=1.0, source="plan.md")]
    )
    assert "Nenne zu jedem Punkt die Datei in Klammern." in msg.text
    assert "Verwende nur Inhalte aus den Textstellen." in msg.text
    assert "Wenn nichts passt, sage das." in msg.text
    assert "[Source: plan.md]" in msg.text
