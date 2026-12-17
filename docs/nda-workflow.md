# NDA-Workflow: Übernahme-Unterlagen lokal aufbereiten

Verkäuferunterlagen (PDF, CSV, ODS/XLSX, DOCX, E-Mail, Bilder) werden **ausschließlich lokal** verarbeitet:
Einlesen, Auswertung durch das lokale Modell (Ollama) und Anonymisierungs-Check. Es gibt keinen Netzwerkzugriff
außer dem lokalen Ollama-Ziel (localhost oder privates LAN). Dateinamen erscheinen im Ergebnis nicht.

## Aufruf

Im Box-Image (Docker) ist der Befehl `jarvis nda` enthalten. Der Ollama-Dienst läuft im internen Netz,
der Standard-URL ist deshalb per Umgebungsvariable zu setzen, z. B. `INSELHORT_OLLAMA_URL=http://ollama:11434`.

```bash
jarvis nda /data/nda/verkaeufer-1 --out /data/nda/ergebnis.md --blocklist /data/nda/blockliste.txt
```

Außerhalb des Containers: `python -m openjarvis.nda ...` mit denselben Argumenten.

Erlaubte Ziele: localhost, private IP-Adressen und Einzelnamen ohne Punkt (Docker-Dienstname). Alles andere wird abgelehnt.
Optionen per Umgebungsvariable: `INSELHORT_OLLAMA_URL` (Standard `http://localhost:11434`),
`INSELHORT_NDA_MODEL` (Standard `qwen2.5:7b`), `INSELHORT_NDA_CTX` (Standard `16384`, sonst kürzt Ollama den Prompt still).

## Blockliste

Eine Zeile je Begriff, `#` für Kommentare. Liegt außerhalb des Repos, nie committen.
Namen von Personen und Firmen erkennt der Check nur über diese Liste.

```text
# Beispiel, synthetisch
Max Mustermann
Musterfirma GmbH
```

## Ablauf

1. Dateien einlesen. Dokumente bekommen neutrale Labels („Dokument 1“).
2. Lokales Modell erstellt Kennzahlen-Tabelle, Trends, Risiken, offene Fragen.
3. Regelcheck auf die Ausgabe: Mail, IBAN, Telefon, Domain, Adresse, USt-/Steuer-/HR-Nummer, IP, Blockliste.
   Treffer werden durch `[entfernt: personenbezogen]` ersetzt, danach läuft der Check ein zweites Mal.
4. Die Prüfzeile stammt aus diesem Check: `ja`, wenn die zweite Runde nichts findet, sonst `nein`
   mit Vorspann „NICHT WEITERGEBEN“. Exit-Code 2 bei `nein`.

## Grenzen

- Namen ohne Blockliste werden nicht erkannt. Die Blockliste ist deshalb Pflicht.
- Scan-PDFs und Bilder brauchen Tesseract (`deu`), sonst bleiben sie leer und werden im Ergebnis vermerkt.
- Die Prüfzeile ist ein Mustercheck, kein Ersatz für die Durchsicht durch einen Menschen vor der Weitergabe.
