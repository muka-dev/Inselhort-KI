<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/inselhort_logo_dark.png">
  <img alt="Inselhort" src="assets/inselhort_logo.png" width="420">
</picture>

# Inselhort KI

*Die KI-Software der Inselhort-Box: offline, im Firmennetz, ohne Rückweg nach außen.*

![Lizenz Kern: AGPL-3.0](https://img.shields.io/badge/Kern-AGPL--3.0-blue)
![Upstream: Apache-2.0](https://img.shields.io/badge/Upstream-Apache--2.0-green)
![Python](https://img.shields.io/badge/python-%3E%3D3.11-blue)

</div>

---

## Was ist Inselhort?

Inselhort ist ein vorkonfigurierter Mini-Server mit offenem KI-Modell, Firmenwissen und Notfallplänen. Die Daten bleiben im Haus. Die Box läuft ohne Internet und, mit dem Paket Autark, auch ohne Netzstrom (Batterie und Solar).

**Zielgruppe:** Steuerberater, Notare und Mittelstand: Betriebe, die vertrauliche Daten nicht in eine US-Cloud geben dürfen oder wollen und bei Ausfall von Internet, Cloud oder Strom weiterarbeiten müssen.

**Dieses Repository** ist die KI-Software der Box: ein Fork von [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) (Stanford Hazy Research), angepasst für den Offline-Betrieb. Compose-Stack, Firewall, Modelle und Crawler liegen im Box-Repo.

## Offline-Prinzip

- **Kein Egress:** Die Box sperrt ausgehende Verbindungen per Firewall. Zugriff nur über das Firmennetz (LAN).
- **Keine Telemetrie:** Analytics ist upstream standardmäßig aus. Die Box setzt zusätzlich leere Analytics-Ziele in der `config.toml`.
- **Modelle per USB:** Es werden keine Modelle aus dem Netz nachgeladen. Offene Modelle kommen geprüft per USB auf die Box.
- **Lokale Inferenz:** Ollama läuft auf der Box selbst, ohne Cloud-API.

## Schnellstart (Entwicklung)

Für die fertige Box ist das nicht nötig. Zum Entwickeln und Testen aus dem Quellcode:

```bash
git clone https://github.com/muka-dev/Inselhort-KI.git
cd Inselhort-KI
git checkout inselhort
uv sync --extra dev
uv run jarvis doctor     # Status prüfen
uv run jarvis            # Chat starten
uv run jarvis gui        # Browser-Oberfläche (Node.js 22+)
```

Modellkandidat für Tests auf Standard-Hardware: `qwen3.5:4b` (Q4_K_M, ca. 3,4 GB) über Ollama. Das Testergebnis folgt hier, sobald es vorliegt.

> Die Einzeiler-Installer von Upstream (`curl ... | bash`) laden Software und Modelle aus dem Netz und gehören **nicht** zum Inselhort-Betrieb.

## Branches und Lizenz

| Branch | Zweck |
|---|---|
| `inselhort` | Arbeits- und Standard-Branch mit unseren Änderungen |
| `main` | unveränderter Spiegel von Upstream |

| Teil | Lizenz |
|---|---|
| Kern-Software (eigene Änderungen, Commits `inselhort:`) | [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.html) |
| Upstream-Dateien (OpenJarvis) | [Apache-2.0](LICENSE), `LICENSE` und `NOTICE` unverändert |
| Hardware-Entwürfe der Box | CERN-OHL-S |
| Name **Inselhort**, Logo und Siegel | nicht lizenziert, Rechte bei uns |

Upstream aktualisieren: siehe [INSELHORT.md](INSELHORT.md).

## Danksagung an OpenJarvis

Inselhort KI baut auf [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) auf, entwickelt am [Hazy Research](https://hazyresearch.stanford.edu/) und [Scaling Intelligence Lab](https://scalingintelligence.stanford.edu/) der Stanford University im Rahmen von [Intelligence Per Watt](https://www.intelligence-per-watt.ai/). Vielen Dank an das Team. Dokumentation, Agenten, Skills und Presets: [open-jarvis.github.io/OpenJarvis](https://open-jarvis.github.io/OpenJarvis/). Der Fork ist kein offizielles Stanford- oder OpenJarvis-Produkt.

Zum Beitragen siehe [CONTRIBUTING.md](CONTRIBUTING.md).

## Citation
```bibtex
@misc{saadfalcon2026openjarvispersonalaipersonal,
      title={OpenJarvis: Personal AI, On Personal Devices}, 
      author={Jon Saad-Falcon and Avanika Narayan and Robby Manihani and Tanvir Bhathal and Herumb Shandilya and Hakki Orhun Akengin and Gabriel Bo and Andrew Park and Matthew Hart and Caia Costello and Chuan Li and Christopher Ré and Azalia Mirhoseini},
      year={2026},
      eprint={2605.17172},
      archivePrefix={arXiv},
      primaryClass={cs.LG},
      url={https://arxiv.org/abs/2605.17172}, 
}
```

## Lizenz

Eigene Änderungen: AGPL-3.0. Upstream-Anteile: [Apache 2.0](LICENSE). Details im Abschnitt „Branches und Lizenz“.
