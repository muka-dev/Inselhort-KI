# Kleinigkeiten nach Stufe 2

Stand: 27.12.2026. Grundlage ist `kleinigkeiten-stufe-1.md`, Abschnitt „Vor Kundenstart“.
Sortiert nach Risiko: zuerst, was ein Datenabfluss oder eine Umgehung ist.

## Stufe 2: in diesem PR umgesetzt

1. Netzwächter: Ein freigegebener Name wird beim Verbinden gegen die jetzt aufgelösten
   IPs geprüft. Neue private, Loopback-, Link-local- oder reservierte Adressen werden
   blockiert. Neue öffentliche Adressen werden wie bei CDNs in die Freigabe aufgenommen.
   Auflösungsfehler blockieren (fail-closed).
2. Netzwächter: IPv4-gemappte Adressen (`::ffff:a.b.c.d`) werden auf IPv4 normalisiert
   und gegen IPv4-Einträge geprüft.
3. Firewall (Windows): Port-Bereiche beginnen bei 1 statt 0.

## Bewusst zurückgestellt

Mit Begründung, damit nichts still verloren geht:

- Netzwächter: Unterprozesse (`jarvis ask`, MCP über stdio, `shell_exec`) umgehen den
  Wächter. Eine Lösung ist eine Architekturfrage (Sandbox oder Netz-Namespace), kein
  kleiner PR.
- Firewall: `-AllowDhcp` öffnet UDP 67/68/546/547 für beliebige Ziele. Richtig wäre,
  die Ausnahme auf das lokale Subnetz und 255.255.255.255 zu begrenzen. Das braucht
  einen Test auf einem Windows-System; hier nicht ausführbar.
- Sitzungen: Passwort- oder 2FA-Änderung widerruft laufende Sitzungen nicht. Ein Fix
  braucht prozessübergreifendes Widerrufen.
- Teilweise Sperre: `is_locked()` ist wahr, Klartext kann liegen bleiben. Braucht eine
  Entscheidung zum Verhalten beim Sperren.
- Entsperren: Ein verbrauchter TOTP-Code geht verloren, wenn spätere Vorprüfungen
  scheitern. Betrifft Bedienkomfort, nicht die Sicherheit.
- Host-Bindung: stale `totp_sha256` nach erneutem 2FA-Setup. Folge ist eine Ablehnung
  auf einem neuen Rechner, nicht ein Zugriff. Der Notfallweg steht in der Doku.
- Host-Bindung: `needs_host_code` und `host_state` sind ohne Passphrase lesbar. Geringer
  Informationsabfluss, aber Schnittstellen-Änderung.
- Host-Bindung: MAC-Fallback als Maschinen-ID in Containern. Braucht eine Entscheidung zur
  Maschinen-ID.
- Crypto-Erase: beschädigte Statusdatei schaltet den Schutz ab. Bewusst so akzeptiert.
- Crypto-Erase: Einstellung in `datalock-state.json`, nicht in `config.toml`. Dokumentiert,
  kein Fehler im Verhalten.
- Login: `X-Forwarded-Proto` wird für das Secure-Flag vertraut. Richtig wäre eine Liste
  vertrauter Proxies in der Konfiguration.
- Login: gezielte Sperre eines bekannten Benutzers ohne IP-Grenze; Semaphore ohne
  Warteschlangen-Grenze. Braucht eine Entscheidung zur Grenze.
- Autorisierung: Dienstbetrieb (systemd, launchd, Windows-Aufgabe) ungetestet.
- Konten-CLI: `set-password` mit Platzhalter-Passwort als Anlage-Trick; `serve` greift auf
  `_accounts._read()` zu.

Zu prüfen vor dem Kundenstart: Dienstbetrieb, `-AllowDhcp` und Unterprozesse.
