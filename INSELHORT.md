# Inselhort KI

Dieser Fork von [open-jarvis/OpenJarvis](https://github.com/open-jarvis/OpenJarvis) ist die KI-Software
der **Inselhort**-Box: offline, im Firmennetz, ohne Rückweg nach außen.

- **Lizenz:** Upstream-Dateien bleiben Apache-2.0 (LICENSE und NOTICE unverändert). Eigene Änderungen
  stehen unter AGPL-3.0 und sind im Commit als `inselhort:` gekennzeichnet.
- **Branches:** `main` spiegelt Upstream unverändert. `inselhort` ist unser Arbeits- und Standard-Branch.
- **Box-Stack** (Compose, Firewall, Modelle, Crawler) liegt nicht hier, sondern im Box-Repo. Dort wird
  dieser Fork über `OPENJARVIS_REPO` und einen festen Commit (`OPENJARVIS_REF`) gebaut.
- **Offline:** Upstream schaltet Analytics standardmäßig ab. Die Box setzt zusätzlich leere
  Analytics-Ziele in ihrer `config.toml` und sperrt ausgehende Verbindungen per Firewall.

## Upstream holen

```bash
git remote add upstream https://github.com/open-jarvis/OpenJarvis.git   # einmalig
git fetch upstream
git push origin upstream/main:main                 # main = Spiegel, nie eigene Commits
git checkout inselhort && git merge upstream/main  # eigene Änderungen darüber
uv run pytest tests/analytics tests/server -q       # mindestens diese Tests
git push origin inselhort
```

Danach im Box-Repo `OPENJARVIS_REF` auf den neuen Commit von `inselhort` setzen, Stack bauen und
`netz/check-offline.sh` laufen lassen. Erst dann ausliefern.

## Datenquelle „Ordner / Netzlaufwerk“: OCR und Löschungen

- Scan-PDFs ohne Textebene werden lokal per Tesseract gelesen, sobald `tesseract` installiert ist (Debian/Ubuntu: `apt install tesseract-ocr tesseract-ocr-deu`, Windows: UB-Mannheim-Build mit Sprachpaket deu). Ohne Tesseract bleiben Scans leer. Steuerung: `INSELHORT_OCR=0` (aus), `INSELHORT_OCR_LANG` (Standard `deu`, z. B. `deu+eng`). Maximal 200 Seiten je PDF, kein Netzwerkverkehr.
- Beim Re-Index werden Dateien, die im Ordner nicht mehr existieren, aus dem Index entfernt. Das passiert nur nach vollständigem, fehlerfreiem Durchlauf und nie, wenn der Ordner leer oder nicht erreichbar ist.

## DATEV-Exporte als Drop-in

Der Ordner-Connector erkennt DATEV-Exporte automatisch, ohne DATEV-Schnittstelle und nur lesend:

- **DATEV-Format (EXTF/DTVF-CSV)**: Header-Zeile, Semikolon, CP1252 oder UTF-8. Buchungsstapel, Debitoren/Kreditoren, Kontenbeschriftungen u. a. werden zu lesbarem Text mit Mandant, Berater und Zeitraum (`doc_type=datev_export`).
- **GoBD-Export** (`index.xml` mit Tabellendateien im selben Ordner): Tabellen mit variabler Länge werden gelesen, Festlängen-Tabellen nicht.
- **PDF-Auswertungen** (BWA, Summen und Salden): wie normale PDFs, inklusive OCR.

Einrichtung: Export-Ordner der Kanzlei (z. B. Freigabe `\\server\datev-export`) als Quelle „Ordner“ eintragen. Die Box liest nur und ist kein DATEV-zertifiziertes Produkt; nicht so bewerben.

## Mitmachen

`CONTRIBUTING.md` und `CODE_OF_CONDUCT.md` stammen vom Upstream und gelten für OpenJarvis. Für diesen Fork gilt zusätzlich:

- Pull Requests gehen gegen `inselhort`. `main` spiegelt den Upstream und bekommt keine eigenen Commits.
- Eigene Commits tragen das Präfix `inselhort:`. Beiträge stehen unter AGPL-3.0; eine CLA gibt es nicht.
- Neue Funktion heißt neuer Test. Vor dem Einreichen lokal:

```bash
uv sync --locked --extra dev --extra server
uv run maturin develop --manifest-path rust/crates/openjarvis-python/Cargo.toml
uv run pytest tests/ -n auto -q -m "not live and not cloud and not hub"
uv run ruff check src/ tests/ && uv run ruff format --check src/ tests/
```

- Nichts baut im Standard eine Verbindung nach außen auf. Netz-Funktionen sind aus und brauchen ein ausdrückliches Opt-in.
- Keine Aussagen zu Zertifizierungen oder Konformität ohne Nachweis.
- Fehler, die auch OpenJarvis betreffen, zuerst beim Upstream melden.
- Sicherheitslücken: siehe `SECURITY.md`, nicht öffentlich melden.
- Aufgaben und Fehlerberichte: Issues in diesem Repository. Einstieg über die Labels `good first issue` und `help wanted`.
- Verstöße gegen den Verhaltenskodex im Fork: kontakt@inselhort.de.

Die CI (`ci.yml`, `frontend.yml`) läuft für `main` und `inselhort`. Qdrant und LanceDB werden dort nicht installiert; ihre Tests (`tests/tools/test_memory_backends.py`) laufen nur lokal mit `--extra memory-qdrant --extra memory-lancedb`. Für pgvector fehlt ein Test gegen eine echte PostgreSQL-Datenbank.
