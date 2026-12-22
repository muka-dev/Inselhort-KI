# Box einrichten (Autarkie-Sicherheit)

Diese Anleitung führt Schritt für Schritt durch die sichere Ersteinrichtung einer
InselHort-Box. Sie richtet sich an die Elektrofachkraft oder IT-Person, die die Box
aufstellt, und an den Betreiber, der dabei sein muss: **Passphrase und 2FA-Gerät
gehören dem Betreiber**, nicht der Fachkraft.

Was die Schutzebenen bedeuten und wie der Alltag aussieht, steht in
[Autarkie-Box: Sicherheit im Alltag](../user-guide/autarkie-sicherheit.md). Dort liegt
auch das **Wiederherstellungsblatt**, das Sie während der Einrichtung ausfüllen.

**Reihenfolge einhalten.** Die Plattenverschlüsselung kommt zuerst: Was vorher auf
der Platte lag, bleibt ggf. als Rest lesbar.

## Vorbereitung

- Die Box läuft mit installiertem InselHort (`jarvis --help` funktioniert).
- Ein Telefon mit Authenticator-App (zeitbasierte Codes, 6 Stellen, 30 Sekunden).
- Ausdruck des Wiederherstellungsblatts und ein Stift.
- Richtige Uhrzeit und Zeitzone an der Box. Falsche Uhr = abgelehnte 2FA-Codes.
- Administratorrechte für Schritt 1 und 5.

Alle `jarvis`-Befehle legen ihre Dateien im Konfigurationsordner ab
(Standard: `~/.openjarvis`, bei Windows unter dem Benutzerprofil). Wer einen anderen
Ort braucht, setzt vor allen Befehlen die Umgebungsvariable `OPENJARVIS_HOME`.

## 1. Plattenverschlüsselung einschalten

Ebene 1 schützt bei Diebstahl der ganzen Box oder der Platte. Ohne sie ist alles
Weitere nur ein Teilschutz.

- **Windows:** BitLocker in den Einstellungen unter „Geräteverschlüsselung“ oder in der
  Systemsteuerung einschalten. Den Wiederherstellungsschlüssel von Microsoft
  **ausdrucken** und zum Wiederherstellungsblatt legen, nicht im Microsoft-Konto allein
  lassen.
- **Linux:** LUKS bei der Installation des Betriebssystems wählen. Nachträglich lässt
  sich die Systemplatte nicht einfach verschlüsseln; dann neu installieren.
- **macOS:** FileVault unter „Datenschutz & Sicherheit“.

Prüfen, ob InselHort die Verschlüsselung erkennt:

```bash
jarvis datalock status
```

In der Zeile `Plattenverschlüsselung:` sollte „aktiv“ stehen („inaktiv“ = nicht verschlüsselt). Die Prüfung
braucht Administratorrechte; ohne sie meldet die Box „nicht feststellbar“, das ist
dann kein Beweis für unverschlüsselt. Geprüft wird nur das Systemlaufwerk. Liegen
Daten auf einem zweiten Laufwerk, prüfen Sie es selbst.

Einmal die Beschränkung dauerhaft einschalten, damit der Server **nicht startet**, wenn
die Platte unverschlüsselt ist: in `config.toml`

```toml
[security]
require_disk_encryption = true
```

Meldet die Prüfung nur „nicht feststellbar“, startet der Server trotzdem und zeigt eine Warnung.

!!! warning "Ungeprüfte Stellen"
    Ob die Prüfung eine nur *ausgesetzte* BitLocker-Verschlüsselung („Schutz ausgesetzt“)
    erkennt, ist nicht verifiziert. Das Format der deutschen `manage-bde`-Ausgabe ist
    ebenfalls nicht verifiziert. Kontrollieren Sie den Zustand zusätzlich in Windows
    (`manage-bde -status C:`: „Schutzstatus: Schutz aktiviert“).

## 2. Datentresor einrichten

```bash
jarvis datalock init
```

Die Box fragt zweimal nach einer neuen Passphrase. Wählen Sie einen langen Satz, den
nur der Betreiber kennt. **Schreiben Sie sie sofort auf das Wiederherstellungsblatt.**
Ohne Passphrase sind gesperrte Daten verloren.

Hinweise:

- `init` verschlüsselt noch nichts. Gesperrt wird erst mit `jarvis datalock lock`.
- Eine leere oder unbrauchbare Passphrase lehnt die Box ab. Ein vorhandener Tresor wird nie überschrieben.
- Meldet die Box danach „2FA ist noch nicht eingerichtet“, holen Sie das in Schritt 6
  nach.

Zum Testen einmal sperren und entsperren, solange noch keine echten Daten drin sind:

```bash
jarvis datalock lock
jarvis datalock status
jarvis datalock unlock
```

Der Server darf dabei nicht laufen (unter Windows lassen sich geöffnete Datenbanken nicht
verschlüsseln).

## 3. Login-Benutzer anlegen

Für jede Person, die die Oberfläche nutzt, einen eigenen Benutzer anlegen:

```bash
jarvis auth-user create anna
```

Das Passwort hat mindestens 12 Zeichen. Danach den Zwei-Faktor-Code einrichten:

```bash
jarvis auth-user setup-2fa anna
```

Die Box zeigt ein Geheimnis. In der Authenticator-App ein Konto manuell hinzufügen
(zeitbasiert, 6 Stellen), das Geheimnis eintippen, dann den aktuellen Code aus der App
eingeben. Anschließend erscheinen **Wiederherstellungscodes, die nie wieder angezeigt
werden**. Aufschreiben (Blatt, Rückseite), dann das Terminalfenster schließen.

Passwort später ändern:

```bash
jarvis auth-user set-password anna
```

Sitzungen, die schon laufen, bleiben bis zum Ablauf gültig. Zum sofortigen Beenden den
Server neu starten.

Login einschalten, in `config.toml`:

```toml
[security.login]
enabled = true
session_hours = 8
idle_minutes = 30
```

Mit eingeschaltetem Login darf der Server auch an andere Adressen als Loopback
gebunden werden (z. B. `jarvis serve --host 0.0.0.0`). Ohne Login oder API-Schlüssel
bricht `jarvis serve` in diesem Fall ab. Der Login verwendet das Cookie `oj_session`
und einen CSRF-Header; wenn Sie einen Reverse-Proxy davorsetzen, müssen beide
durchgereicht werden (siehe [API-Server](api-server.md#running-behind-a-reverse-proxy)).

## 4. Auto-Sperre und weitere Schalter

In `config.toml`, Abschnitt `[security]`:

```toml
[security]
idle_lock_minutes = 30           # Minuten ohne Anfrage bis zur Auto-Sperre, 0 = aus
require_disk_encryption = true   # Server startet nicht ohne Plattenverschlüsselung
block_egress = true              # Netzwächter, siehe Schritt 5
```

Eine Beispieldatei mit `block_egress` liegt unter
`configs/openjarvis/examples/autarkie-box.toml`. Nach dem Auto-Sperren muss jemand mit
der Passphrase `jarvis datalock unlock` ausführen und `jarvis serve` neu starten.
Wie gut der Ablauf Ende zu Ende funktioniert, ist bisher nur in Einzeltests geprüft.
Testen Sie ihn einmal mit `idle_lock_minutes = 2`.

Optional: Schlüsselvernichtung nach Fehlversuchen. Das ist endgültig; Hinweise stehen
unter [Crypto-Erase](../user-guide/autarkie-sicherheit.md#crypto-erase-optional).

```bash
jarvis datalock crypto-erase --nach 10
```

## 5. Netz sperren

Zwei Schichten, beide nötig:

**a) Netzwächter (Software).** Mit `block_egress = true` verbietet der Server jede
Verbindung ins Internet außer Loopback (damit funktioniert das lokale Ollama weiter).
Prüfen:

```bash
jarvis egress status
jarvis egress log
```

`status` sollte „Kein Ausgang freigegeben (Standard)“ melden und **keinen** Hinweis,
`block_egress` sei aus.

Der Wächter schützt nur den Prozess `jarvis serve`. `jarvis ask` und `jarvis chat`
laufen ohne ihn. Das ist der Grund für die zweite Schicht.

**b) Firewall des Betriebssystems.** Die Skripte laufen ohne Angabe nur im
**Trockenlauf** und zeigen die Regeln an:

```powershell
# Windows (PowerShell als Administrator), Trockenlauf
.\deploy\windows\egress-firewall.ps1 -AllowDhcp -AllowNtp -AllowDns 192.168.1.1
```

```bash
# Linux (nftables), Trockenlauf
sudo deploy/systemd/egress-nft.sh --allow-ntp --allow-dns 192.168.1.1
```

Ersetzen Sie `192.168.1.1` durch den DNS-Server Ihres Routers. Ausnahmen für DHCP, NTP
und DNS sind sinnvoll, weil sonst die Box ihre Adresse oder die Uhr verliert (und mit
falscher Uhr schlagen 2FA-Codes fehl).

Zum Anwenden `-Apply` (Windows) bzw. `--apply` (Linux) anhängen, zum Entfernen `-Remove`
bzw. `--remove`.

!!! danger "Die Skripte wurden nie mit Anwendung getestet"
    Die Firewall-Skripte sind ausschließlich im Trockenlauf geprüft. Sie wurden
    **bisher auf keinem System angewendet.** Ein Fehler kann die Box vom Netz abschneiden
    (auch für den Zugriff aus dem Büronetz) oder die Sperre unwirksam lassen. Die
    Elektrofachkraft oder IT testet die Skripte vor dem Einsatz an einer Box, auf die
    sie notfalls direkt zugreifen kann, und prüft, dass (1) Zugriff aus dem Büronetz
    funktioniert, (2) ein Aufruf einer Internetadresse scheitert und (3) `-Remove` /
    `--remove` die Regeln wieder entfernt.

Nur bei Bedarf freigeben (Einzelheiten im
[Alltagsleitfaden](../user-guide/autarkie-sicherheit.md#das-netz-freigeben-selten)):

```bash
jarvis egress allow beispiel.example --hours 1
jarvis egress revoke
```

Die Software-Freigabe öffnet die OS-Firewall nicht. Wenn die Firewall-Skripte aktiv
sind, muss die Fachkraft sie für diese Zeit anpassen oder das Modell vorab auf einem
anderen Rechner laden und per Datenträger übertragen.

## 6. 2FA für den Betreiber einrichten

Der Betreiber hat ein eigenes 2FA-Geheimnis (nicht das eines Login-Benutzers). Es gilt
für Netzfreigaben, gesperrte Werkzeuge und das Entsperren auf anderer Hardware:

```bash
jarvis restricted-tools setup
```

Ablauf wie bei den Login-Benutzern. Die **10 Wiederherstellungscodes** erscheinen nur
einmal: sofort auf das Wiederherstellungsblatt übertragen. Idealerweise führt der
Betreiber diesen Schritt selbst mit seinem Telefon durch.

Danach prüfen: `jarvis datalock status` zeigt `Host: gebunden`. Ältere Tresore ohne
Bindung werden beim ersten erfolgreichen `unlock` gebunden; die Box meldet das.

## 7. Abnahme

Mit dem Betreiber gemeinsam abhaken:

- [ ] Plattenverschlüsselung aktiv und im Wiederherstellungsblatt vermerkt
- [ ] `jarvis datalock status` zeigt `ENTSPERRT`; nach `lock` und `unlock` bleiben die Daten lesbar
- [ ] Passphrase und alle Wiederherstellungscodes stehen auf dem Blatt, das Blatt liegt getrennt von der Box
- [ ] Login mit 2FA getestet; ein falscher Code wird abgelehnt
- [ ] `jarvis egress status`: kein Ausgang; Zugriff auf eine Internetseite aus der Box scheitert
- [ ] Firewall-Skripte von der Elektrofachkraft/IT getestet (oder bewusst nicht eingesetzt)
- [ ] Auto-Sperre einmal mit kurzer Zeit ausprobiert
- [ ] Zuständige Elektrofachkraft/IT steht auf dem Wiederherstellungsblatt

## Bekannte Grenzen

Vollständige Liste und Erklärungen im
[Alltagsleitfaden](../user-guide/autarkie-sicherheit.md#grenzen-was-die-box-nicht-leistet).
Kurz: Der Netzwächter greift nur im Server, die Firewall-Skripte sind ungetestet, die
Host-Bindung ist eine Richtlinienprüfung ohne kryptografischen Schutz, auf SSDs ist
Überschreiben unzuverlässig, und gegen einen entsperrten, laufenden Rechner mit
Administratorzugriff hilft keine Software.
