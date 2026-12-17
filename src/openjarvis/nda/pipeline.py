# ruff: noqa: E501  (Prompt und Regex-Muster bleiben lesbar am Stück)
"""NDA-Aufbereitung: Unterlagen lokal lesen, lokal per Ollama auswerten, lokal prüfen.

Nur lokale Ziele (localhost oder privates LAN) sind erlaubt. Das Ergebnis trägt die
Prüfzeile aus dem Regelcheck (check.py), nicht die Einschätzung des Modells.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlparse

import httpx

from openjarvis.nda.check import check, redact
from openjarvis.nda.extract import Doc, extract_folder

DEFAULT_URL = os.environ.get("INSELHORT_OLLAMA_URL", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("INSELHORT_NDA_MODEL", "qwen2.5:7b")
DEFAULT_CTX = int(os.environ.get("INSELHORT_NDA_CTX", "16384"))

PROMPT = """Du wertest vertrauliche Unternehmensunterlagen für eine Übernahmeprüfung aus.
Die Unterlagen stehen unten. Erzeuge NUR das Ergebnis im folgenden Format.

Regeln:
- Keine Namen von Personen, Kunden, Partnern oder Lieferanten. Stattdessen „Partner A“, „Kunde 1“ usw.
- Keine Firmennamen, Domains, Adressen, Kontonummern, E-Mails, Telefonnummern.
- Keine Rohdaten, keine Einzelbelege, keine Zitate aus Dokumenten.
- Branche nur grob benennen (z. B. „Online-Dienst, werbefinanziert“).
- Beträge gerundet auf 1.000 €, Anteile in %.
- Wenn etwas nicht sicher anonymisierbar ist: weglassen und als „[entfernt: personenbezogen]“ markieren.

Aufgaben:
1. Kennzahlen-Tabelle (letzte 3 Jahre + laufendes Jahr): Umsatz gesamt und nach Erlösquelle (%),
   Kostenblöcke (Personal, Miete, Infrastruktur, Marketing, Sonstiges), Ergebnis vor Unternehmerlohn,
   Mitarbeiterzahl, Kunden-/Nutzerzahl, Anteil größter Kunde/Partner, Top-3, Vertragslaufzeiten.
   Wenn eine Angabe fehlt: „nicht belegt“.
2. Trends je Kennzahl: steigend, stabil oder fallend, plus CAGR.
3. Risiken und Auffälligkeiten als Stichpunkte (fehlende Verträge, Abhängigkeiten, Widersprüche, fehlende Belege).
4. Offene Fragen an den Verkäufer.

Ausgabeformat, genau diese Abschnitte in Markdown:
## Kennzahlen-Tabelle
## Trends
## Risiken
## Offene Fragen
"""


@dataclass(frozen=True)
class Result:
    text: str
    clean: bool
    found: int
    left: int


def build_prompt(docs: Iterable[Doc]) -> str:
    parts = [PROMPT, "\n## Unterlagen\n"]
    for d in docs:
        note = f" [{d.note}]" if d.note else ""
        parts.append(f"\n### {d.label} ({d.kind}){note}\n{d.text}\n")
    return "".join(parts)


def _require_local(url: str) -> None:
    """Erlaubt localhost, private IPs und Einzelnamen ohne Punkt (Docker-Dienstname, z. B. ollama)."""
    host = urlparse(url).hostname or ""
    if host == "localhost" or ("." not in host and host):
        return
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(
            "Nur localhost oder ein privates LAN-Ziel ist erlaubt."
        ) from None
    if not (ip.is_loopback or ip.is_private):
        raise ValueError("Nur localhost oder ein privates LAN-Ziel ist erlaubt.")


def ollama_generator(
    url: str, model: str, num_ctx: int = DEFAULT_CTX
) -> Callable[[str], str]:
    """Ruft Ollama lokal auf. num_ctx setzen, sonst kürzt Ollama den Prompt still."""
    _require_local(url)

    def generate(prompt: str) -> str:
        resp = httpx.post(
            f"{url.rstrip('/')}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0, "num_ctx": num_ctx},
            },
            timeout=1800,
        )
        resp.raise_for_status()
        return resp.json()["response"]

    return generate


def analyze(
    folder: Path,
    *,
    generate: Callable[[str], str],
    terms: Iterable[str] = (),
    max_chars: int = 60_000,
) -> Result:
    terms = list(terms)
    docs = extract_folder(folder, max_chars=max_chars)
    raw = generate(build_prompt(docs))
    found = check(raw, terms)
    body = redact(raw, found)
    left = check(body, terms)  # zweite Runde: Redaktion darf nichts übrig lassen
    clean = not left
    verdict = "ja" if clean else "nein"
    footer = (
        "\n\n---\n"
        f"Prüfung (lokaler Regelcheck): {len(found)} Treffer entfernt, "
        f"{len(left)} verbleibend, {len(docs)} Dokumente gelesen.\n\n"
        f"Enthält keine personenbezogenen oder identifizierenden Daten: {verdict}\n"
    )
    text = body + footer
    if not clean:
        text = "NICHT WEITERGEBEN: Prüfung nicht bestanden.\n\n" + text
    return Result(text=text, clean=clean, found=len(found), left=len(left))


def _load_terms(path: str | None) -> list[str]:
    if not path:
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="openjarvis.nda", description=__doc__)
    p.add_argument("folder", type=Path, help="Ordner mit den Verkäuferunterlagen")
    p.add_argument("--out", type=Path, required=True, help="Ausgabedatei (Markdown)")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--ollama-url", default=DEFAULT_URL)
    p.add_argument(
        "--blocklist",
        help="Datei mit Namen/Firmen, eine Zeile je Begriff, # für Kommentar",
    )
    p.add_argument("--max-chars", type=int, default=60_000)
    args = p.parse_args(argv)

    result = analyze(
        args.folder,
        generate=ollama_generator(args.ollama_url, args.model),
        terms=_load_terms(args.blocklist),
        max_chars=args.max_chars,
    )
    args.out.write_text(result.text, encoding="utf-8")
    status = "bestanden" if result.clean else "NICHT bestanden, Datei nicht weitergeben"
    print(
        f"Prüfung {status}: {result.found} Treffer entfernt, {result.left} verbleibend. Ausgabe: {args.out}"
    )
    return 0 if result.clean else 2


if __name__ == "__main__":
    sys.exit(main())
