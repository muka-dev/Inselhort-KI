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
