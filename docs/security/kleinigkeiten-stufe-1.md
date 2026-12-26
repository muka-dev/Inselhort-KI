# Zurückgestellte Kleinigkeiten nach Stufe 1

Stand: 26.12.2026. Grundlage ist der Abschlussbericht Autarkie-Sicherheit vom 22.12.2026
(Abschnitt „Zurückgestellte Kleinigkeiten“). Die Punkte sind in drei Gruppen sortiert.

## Stufe 1: in diesem PR umgesetzt

1. Login: Antwortzeit gleich, egal ob das Passwort stimmt (Dummy-2FA-Rechnung).
2. Fehlversuchs-Zähler verfallen nach 15 Minuten ohne Versuch.
3. CSRF-Herkunftsprüfung nutzt nur den Host-Header, nicht `X-Forwarded-Host`.
4. Beschädigte `accounts.json` wird nie überschrieben; Anmeldung scheitert sauber statt mit 500.
5. Tests für Sperre nach Wiederherstellungscodes.
6. Tests für Verfall der Fehlversuche, Schutz der Konten-Datei und CSRF mit gefälschtem Host.
7. Doku: ehrliche Grenzen (Sitzungen nach Passwortänderung, Reverse-Proxy, Sperrverhalten).

## Vor Kundenstart: eigene kleine PRs

Sicherheitsrelevant, aber mit eigener Prüfung oder Entscheidung:

- Netzwächter: Verbindung zu Hostnamen wird nicht gegen die IP-Freigabe geprüft.
- Netzwächter: Unterprozesse (`jarvis ask`, `chat`, MCP über stdio) umgehen den Wächter.
- Netzwächter: IPv4-gemappte Adressen werden nicht gegen IPv4-Einträge geprüft (schließt zu, aber unvollständig).
- Firewall-Skripte: Port-Bereiche beginnen bei 0, nie scharf ausgeführt; `-AllowDhcp` öffnet UDP 67/68/546/547 für beliebige Ziele.
- Firewall-Skripte: nicht-TCP/UDP/ICMP-Protokolle unter Windows nicht gesperrt.
- Teilweise Sperre: `is_locked()` ist wahr, Klartext kann liegen bleiben (Stromausfall beim Sperren).
- Entsperren: Konsumierter TOTP-Code geht verloren, wenn spätere Vorprüfungen scheitern.
- Host-Bindung: stale `totp_sha256` nach erneutem 2FA-Setup auf demselben Host.
- Host-Bindung: `needs_host_code` und `host_state` lesbar ohne Passphrase.
- Crypto-Erase: beschädigte Statusdatei schaltet den Schutz ab (fail-open, bewusst akzeptiert, aber zu prüfen).
- Crypto-Erase: Einstellung liegt in `datalock-state.json`, nicht in `config.toml`.
- Sitzungen: Passwort- oder 2FA-Änderung widerruft laufende Sitzungen nicht (dokumentiert; ein Fix braucht ein prozessübergreifendes Widerrufen).
- Login: gezielte Sperre eines bekannten Benutzers, keine IP-Grenze; Semaphore ohne Warteschlangen-Grenze.
- Login: `X-Forwarded-Proto` wird für das Secure-Flag vertraut.
- Autorisierung: Dienstbetrieb (systemd, launchd, Windows-Aufgabe) ungetestet; Auto-Sperre unter Dienst möglicherweise wirkungslos.
- Host-Bindung: MAC-Fallback als Maschinen-ID in Containern; geklonte Systeme teilen die ID.
- Konten-CLI: `set-password` mit Platzhalter-Passwort als Anlage-Trick; `serve` greift auf `_accounts._read()` zu.

## Später: Kleinigkeiten ohne Sicherheitswirkung

- Passphrase: NFC-Normalisierung und Surrogat-Absturz (Task 2).
- Dateiverarbeitung: `.shred`-Bereinigung trifft alle `*.shred`; Verzeichnis-`fsync` fehlt; ganze Dateien im RAM.
- Symlink-Ziele werden überschrieben; hart verlinkte Inodes werden genullt.
- Windows: `PermissionError` nicht in `DatalockError` verpackt; Hinweis „Server vorher beenden“ nach dem Sperren.
- `status` zeigt ENTSPERRT bei nicht eingerichtetem oder teilweise gesperrtem Tresor.
- Schlüsseldatei: Felder für scrypt/Version sind tot.
- Log-Trimmen nicht atomar; Konflikt-Kopien (`*.konflikt-*`) ohne Hinweis.
- `PASSIVE_WS_PATHS` ist ungenutzt; zweiter Serverstart überschreibt Marker.
- `_pid_alive` behandelt `PermissionError` als tot.
- Test-Nits: tautologische Zeilen, `_code()`-Trick an Schrittgrenzen, `import pytest` mitten in der Datei.
- Lint: E501 in `tests/security/test_disk_check.py`.
- Deutsche Texte für `manage-bde` nicht auf echtem System geprüft.
- BitLocker im Übergang wird als unverschlüsselt gemeldet; fscrypt/ZFS/ecryptfs als nicht erkannt.
- CHANGELOG auf Englisch; `mkdocs build --strict` nicht gelaufen.
- Hinweis auf Netzwächter-Dienst: `systemd KillMode` kann Helfer mitreißen.
