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
