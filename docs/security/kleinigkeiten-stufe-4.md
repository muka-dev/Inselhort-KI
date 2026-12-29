# Kleinigkeiten nach Stufe 4

Stand: 29.12.2026. Schließt die Rückfragen aus `kleinigkeiten-stufe-3.md` ab, soweit
Sukram entschieden hat. Die Entscheidungen stammen aus seiner Antwort vom 29.12.

## Umgesetzt

1. **Vertraute Proxys:** `X-Forwarded-Proto` zählt nur noch, wenn die echte Verbindung
   von einer IP aus `[security.login] trusted_proxies` kommt. Standard ist leer, also
   gilt das Secure-Flag nur bei echtem HTTPS.
   Beispiel: `trusted_proxies = ["127.0.0.1"]`
2. **Login-Grenze je IP:** 8 Fehlversuche je Absender-IP sperren die IP 300 Sekunden.
   Die Sperre pro Benutzername (5 Fehlversuche) bleibt. Hinter einem gemeinsamen Proxy
   teilen sich alle Nutzer eine IP. Dann trifft die Sperre alle. Dort `trusted_proxies`
   und ein eigenes Netz einplanen.
3. **Maschinen-ID:** Ohne `/etc/machine-id` (Windows, macOS) bzw. IOPlatformUUID
   wird eine zufällige ID einmal im Konfigurationsordner abgelegt (`machine-id`).
   Sie ersetzt den MAC-Fallback.

- **Windows-Netzsperre (PR 44):** `deploy/windows/egress-firewall.ps1` blockt alle IP-Protokolle
  außer TCP, UDP und ICMP, je Protokollnummer eine Regel (wie `policy drop` unter Linux).
  Ungetestet auf Windows.
- **2FA-Code beim Entsperren (PR 44):** Scheitert das Entsperren nach bestätigter 2FA,
  wird der TOTP- bzw. Wiederherstellungscode wieder freigegeben. Die 2FA steht weiter
  vor dem Entschlüsseln. Wiederholen kann den Code nur, wer auch die Passphrase hat.
- **Crypto-Erase fail-closed (PR 44):** Ist `datalock-state.json` beschädigt, wird keine
  Passphrase geprüft, nichts gezählt und nichts gelöscht.

## Achtung bei Umstellung (Punkt 3)

Ein Tresor, der bisher über eine MAC-Adresse gebunden war, sieht danach einen anderen
Host. Der Start verlangt dann die 2FA-Bestätigung wie beim Umzug. Geklonte Systeme mit
kopiertem Konfigurationsordner teilen weiterhin die ID.

## Zurückgestellt

- **Teilweise Sperre (Reihenfolge Klartext/Schlüssel):** Die Löschreihenfolge bleibt. Die heutige
  Reihenfolge ist schon die sichere: Der Klartext wird erst nach dem Schreiben der
  verschlüsselten Datei überschrieben (`_lock_group`). Klartext zuerst zu löschen,
  würde bei einem Fehler beim Verschlüsseln Daten vernichten. Offen ist nur, was
  beim Start passiert, wenn Klartext neben einer verschlüsselten Datei liegen bleibt.
  Entschieden (Sukram, 29.12.): Der Start verweigert dann mit dem Hinweis
  `jarvis datalock lock`, und der Befehl räumt auf.
- `-AllowDhcp` (Windows-Test nötig), Dienstbetrieb (ungetestet), Unterprozesse am
  Netzwächter (Architekturfrage).
