# Design: Bildgenerierung mit Qwen-Image (opt-in)

Status: Umgesetzt als Basis (Adapter, Route, Tests mit Fake-Dienst). Echter GPU-Lauf offen. Stand 2026-12-30.

## 1. Anforderungen

**Funktional**
- Aus einem Text-Prompt ein Bild erzeugen (Qwen-Image), lokal, ohne Cloud.
- Ein OpenAI-kompatibler Endpunkt `POST /v1/images/generations` (nur `prompt`, `size`, `n`, `seed`, `response_format=b64_json`).
- Chat-Oberfläche kann Bilder anzeigen. Kein Bild-Feature ohne Schalter.

**Nicht funktional**
- Kein Egress: Dienst nur loopback oder privates LAN (Prüfung in der Konfiguration).
- Opt-in: Standard ist aus. Ohne laufenden Bild-Dienst liefert der Endpunkt `503` mit klarer Meldung, keine Abstürze.
- Hardware-ehrlich: Die Box ohne GPU bekommt das Feature nicht. Es erscheint als „nicht verfügbar“.
- Speicher: Modellgewichte liegen nicht im 10-GB-Datenvolumen der Box (Qwen-Image ist zu groß). Erzeugte Bilder dagegen schon, mit Obergrenze.

**Randbedingungen**
- Ollama erzeugt keine Bilder. Es bleibt für Text und Vision zuständig.
- Vorhandene Architektur: Python-Paket `openjarvis`, Konfiguration über `core/config.py`, Server-Routen in `server/`.
- Upstream-Kern bleibt unverändert, Änderungen nur additiv.

## 2. Hardware-Realität

| Umgebung | Machbar? | Begründung |
|---|---|---|
| Box Slim / Standard (ohne GPU) | Nein | Qwen-Image braucht eine dedizierte GPU. Feature bleibt aus. |
| Box Autark (ggf. mit GPU) | Später | Nur mit dGPU, nicht Teil der Grundbox. |
| Windows-Test, Vulkan-iGPU | Nur Verbindungstest | iGPU-Speicher und 10 GB reichen nicht für Qwen-Image. Test mit Stub/Mock, echte Erzeugung nicht. |
| Dediziertes GPU-Gerät (16–24 GB VRAM) | Ja | Realer Abnahmetest. Hardware offen. |

Konsequenz für die Website: Ampel „Gebaut, mit Tests“ und „Hardware-Abnahme offen“. Nie Grün ohne echten GPU-Lauf.

## 3. Architektur

```
Chat-UI / API-Client
        |
        v
openjarvis server  POST /v1/images/generations
        |  (Validierung, Größenlimit, Konfig-Check)
        v
openjarvis.image.ImageBackend  (Protokoll)
        |
        v
ComfyUI-Adapter (HTTP, nur loopback/LAN)
        |  POST /prompt  ->  GET /history/{id}  ->  GET /view
        v
ComfyUI-Dienst (eigener Prozess, eigene Umgebung)
        |
        v
Qwen-Image-Modell (GPU, Gewichte außerhalb des Datenvolumens)
```

**Warum ComfyUI als eigener Dienst und nicht diffusers im Kernprozess**
- Trennt Abhängigkeiten (torch, CUDA/ROCm) vom Kern. Der Kern bleibt schlank.
- Qwen-Image-Workflows sind in ComfyUI fertig verfügbar, Speicher- und GPU-Verwaltung inklusive.
- Fehler im Bild-Dienst reißen den Chat nicht mit.

**Warum nicht Ollama:** Ollama erzeugt keine Bilder (festgestellt).

## 4. Komponenten (Umfang)

1. `src/openjarvis/image/backend.py`: Protokoll `ImageBackend.generate(prompt, size, n, seed) -> list[bytes]`, Fehlerklassen.
2. `src/openjarvis/image/comfyui.py`: Adapter. Lädt eine Workflow-Vorlage (JSON), setzt Prompt, Größe, Seed, schickt sie an `/prompt`, pollt `/history`, lädt Bytes über `/view`. Timeout hart begrenzt.
3. `src/openjarvis/image/workflows/qwen_image.json`: Vorlage. Platzhalter für Prompt, Breite, Höhe, Seed.
4. `src/openjarvis/image/safety.py`: Prüft Basis-URL (nur loopback oder privates Netz), Größen-Obergrenze (z. B. 1024×1024), `n <= 2`, Prompt-Länge.
5. Konfiguration (Umsetzung): per Umgebungsvariablen statt `[image]`-Abschnitt, damit der Kern unberührt bleibt. `INSELHORT_IMAGE_ENABLED=1` schaltet ein, `INSELHORT_IMAGE_URL` (Standard `http://127.0.0.1:8188`). Timeout und Tageslimit sind offen.
6. Route in `server/`: `POST /v1/images/generations`. Ohne `enabled` oder ohne erreichbaren Dienst: `503` mit Begründung.
7. Speicher: erzeugte Bilder in `data/images/`, Obergrenze per Konfig, älteste zuerst entfernen.

**Nicht im Umfang**
- Bildbearbeitung, Video, LoRA-Verwaltung, Modell-Download (Downloads sind in der Box verboten, Modelle kommen per USB).
- UI-Galerie im ersten Schritt. Die Route reicht.

## 5. Datenfluss und Fehler

- Anfrage validieren (Größe, n, Prompt) → Konfig prüfen (enabled, Host erlaubt) → Dienst erreichbar? → Workflow senden → auf Ergebnis warten (Timeout) → Bytes prüfen (PNG-Signatur) → zurückgeben.
- Fehlerklassen: `ImageDisabled` (503), `ImageBackendUnavailable` (503), `ImageTimeout` (504), `ImageInvalidRequest` (400), `ImageBackendError` (502).
- Keine Wiederholung bei `ImageInvalidRequest`. Bei Verbindungsfehler genau ein Retry, dann 503.

## 6. Sicherheit und Datenschutz

- Basis-URL nur `127.0.0.1`, `localhost` oder privates Netz. Öffentliche Hosts werden beim Start abgelehnt.
- Prompt und Bilder verlassen den Rechner nicht. Logs enthalten keine Prompts im Klartext (nur Länge und Dauer).
- Kein Egress-Pfad neu öffnen: Firewall-Regeln bleiben unangetastet.

## 7. Skalierung und Wiedersehen

- Heute: ein Dienst, eine GPU, serielle Anfragen (Queue im Adapter, Größe 1).
- Später: mehrere GPUs über mehrere Basis-URLs (Round-Robin), wenn Kunden das brauchen.
- Revisit: sobald Qwen-Image auf einer Box-Hardware-Variante mit dGPU gemessen wurde, Speicher und Latenz neu bewerten.
- Mistral Ministral (Text, siehe Projektspeicher) ist unabhängig davon.

## 8. Trade-offs

| Entscheidung | Gewinn | Preis |
|---|---|---|
| Externer ComfyUI-Dienst | Kern bleibt schlank, Modell austauschbar | Ein zusätzlicher Prozess zu betreiben |
| Opt-in, Standard aus | Keine Überraschung auf der Grundbox | Feature ist standardmäßig unsichtbar |
| OpenAI-kompatible Route | Bekannte Form für Clients | Teilmenge der Parameter |
| Seriell, Größe 1 | Einfach, GPU-schonend | Durchsatz gering |

## 9. Erfolgsratio (Einschätzung)

- Adapter, Route und Tests mit Stub-Dienst umsetzen: ca. 80 %.
- Echte Qwen-Image-Erzeugung auf Box-Hardware (ohne GPU) : ca. 5 %. Auf dGPU-Gerät: ca. 60 %, abhängig von Verfügbarkeit des Testgeräts.

## 10. Offene Punkte

- Welche GPU steht für den Abnahmetest zur Verfügung? (Sponsoren-Anfragen laufen.)
- Lizenz der Qwen-Image-Gewichte prüfen, bevor sie an Kunden ausgeliefert werden.
- Website-Claims im selben oder folgenden PR anpassen (Projektregel).

## 11. Umsetzungsstand

- Gebaut: `openjarvis.image` (Protokoll, Adapter, Limits), Route `POST /v1/images/generations`, 20 Tests (Fake-ComfyUI).
- Nicht geprüft: Workflow-Vorlage `workflows/qwen_image.json` gegen einen echten ComfyUI-Start mit Qwen-Image-Gewichten (Knotennamen und Modelldateien müssen dort bestätigt werden).
- Vorbestehend rot, nicht durch diese Änderung: 2 Tests in `tests/server/test_connectors_router.py` (Netzwerk-Sperre des Proxys).

## 5. GPU auf Abruf (Hetzner Cloud), Status: gebaut, ohne echten Lauf

Für Nutzer ohne lokale GPU: Ein Server mit GPU startet nur für einen bestätigten Abruf, erzeugt das Bild und wird danach gelöscht.

**Ablauf** (`src/openjarvis/image/gpu.py`)
1. `GET /v1/images/gpu/quote` zeigt Typ, Standort und Obergrenze in Euro.
2. `POST /v1/images/gpu/generations` mit `confirm: true` ist Pflicht. Ohne Bestätigung: `409`, kein API-Aufruf.
3. Vor dem Start werden alte Server mit Label `inselhort-gpu=job` gelöscht (Absturzreste).
4. Server anlegen aus Snapshot (ComfyUI + Qwen-Image-Gewichte), warten auf `running` und `/system_stats` über WireGuard.
5. Bild erzeugen, danach Server löschen. Das Löschen läuft im `finally`, auch bei Fehler oder Zeitüberschreitung.

**Kostenbremsen**
- Harte Laufzeit `INSELHORT_GPU_MAX_MINUTES` (Standard 10, höchstens 15).
- Abrechnung stündlich: Die Obergrenze ist `EUR/h × ceil(Minuten/60)`. Der Euro-Preis kommt aus `INSELHORT_GPU_EUR_PER_HOUR`, aus der Hetzner-Konsole, nicht aus dem Code.
- Ein Abruf gleichzeitig (`409`).
- Snapshot-Speicher kostet laufend. Er gehört in die Kostenrechnung.

**Konfiguration** (nur Umgebung, nie im Repo)

| Variable | Bedeutung |
|---|---|
| `INSELHORT_GPU_ENABLED=1` | Schalter, Standard aus |
| `HCLOUD_TOKEN` | Hetzner-API-Token, nur im Server |
| `INSELHORT_GPU_SERVER_TYPE` | Servertyp mit GPU, vor Aktivierung in der Konsole prüfen |
| `INSELHORT_GPU_SNAPSHOT_ID` | Snapshot mit ComfyUI und Gewichten |
| `INSELHORT_GPU_EUR_PER_HOUR` | Preis pro Stunde aus der Konsole |
| `INSELHORT_GPU_BASE_URL` | ComfyUI über WireGuard, z. B. `http://10.8.0.2:8188` |
| `INSELHORT_GPU_LOCATION` | Standort, Standard `nbg1` |
| `INSELHORT_GPU_MAX_MINUTES` | Laufzeitgrenze, Standard 10 |

**Offen, vor Aktivierung zu klären**
- Ob Hetzner einen GPU-Typ in der Cloud-API (stündlich, löschbar) anbietet. Die Recherche fand nur Dedicated-GEX-Server (monatlich, Einrichtungsgebühr). Für den 5-Minuten-Betrieb ist nur die Cloud-Variante geeignet.
- Preis und Verfügbarkeit aus der Konsole, nicht aus Drittseiten.
- Ein echter Lauf mit Snapshot ist offen. Alle Tests nutzen Attrappen.
