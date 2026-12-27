# Kleinigkeiten nach Stufe 3

Stand: 27.12.2026. Grundlage sind `kleinigkeiten-stufe-1.md` und `kleinigkeiten-stufe-2.md`.
Ausgewählt nach Risiko: zuerst, was ein Konto länger offen lässt, als der Betreiber meint.

## Stufe 3: in diesem PR umgesetzt

1. Sitzungen: Passwort- oder 2FA-Änderung beendet die laufenden Sitzungen des Kontos
   sofort, auch wenn die Änderung im CLI-Prozess läuft. Die Konten-Datei trägt dafür
   eine Sitzungs-Epoche, die der Server bei jeder Prüfung liest. Ist die Datei kaputt,
   gilt keine Sitzung (fail-closed).
2. Konten-CLI: Der Anlage-Trick (`set-password` mit Platzhalter-Passwort) ist weg.
   Namensprüfung läuft über `check_username`.
3. `serve` liest die Benutzerzahl über `accounts.has_users()` statt über `_read()`.

Tests: `tests/security/test_accounts.py` (Epoche, Änderung über getrennte Speicher,
kaputte Datei, 2FA-Einrichtung). Doku: `docs/user-guide/autarkie-sicherheit.md` und
`docs/deployment/box-einrichtung.md` nennen die alte Neustart-Pflicht nicht mehr.

Ehrliche Grenze: Die Epoche liest der Server bei jeder Sitzungsprüfung aus der
Konten-Datei. Das kostet einen kleinen Dateizugriff pro Anfrage. Bei Bedarf später
mit Dateizeit-Cache lösen.

## Bewusst zurückgestellt: braucht eine Entscheidung

Diese Punkte haben einen Zielkonflikt oder brauchen Tests auf echter Hardware. Sie
stehen hier, damit nichts still verloren geht.

- Login: `X-Forwarded-Proto` wird für das Secure-Flag vertraut. Die saubere Lösung ist
  eine Liste vertrauter Proxies in der Konfiguration. Frage: Soll das Standard-Verhalten
  auf „nur echtes HTTPS“ umgestellt werden, auch wenn ein TLS-Proxy davor steht?
- Teilweise Sperre: `is_locked()` ist wahr, Klartext kann liegen bleiben. Frage: Beim
  Sperren zuerst alles löschen oder zuerst den Schlüssel?
- Login: keine IP-Grenze und keine Warteschlangen-Grenze für die Semaphore. Frage: Welche
  Grenze pro IP ist akzeptabel?
- Host-Bindung: MAC-Fallback als Maschinen-ID in Containern. Frage: Soll eine zufällige,
  gespeicherte Maschinen-ID dafür gelten?
- Firewall: `-AllowDhcp` öffnet UDP 67/68/546/547 für beliebige Ziele. Die Einschränkung
  auf das lokale Subnetz braucht einen Test auf Windows.
- Netzwächter: Unterprozesse (`jarvis ask`, MCP über stdio, `shell_exec`) umgehen den
  Wächter. Das ist eine Architekturfrage (Sandbox oder Netz-Namespace).
- Dienstbetrieb (systemd, launchd, Windows-Aufgabe) ist ungetestet.

## Bewusst zurückgestellt: ohne Sicherheitswirkung oder Komfort

- Entsperren: Ein verbrauchter TOTP-Code geht verloren, wenn spätere Vorprüfungen scheitern.
- Host-Bindung: stale `totp_sha256` nach erneutem 2FA-Setup auf demselben Host. Folge ist
  eine Ablehnung auf einem neuen Rechner, kein Zugriff.
- Host-Bindung: `needs_host_code` und `host_state` sind ohne Passphrase lesbar. Das ist
  eine Schnittstellen-Änderung für die CLI.
