# Box einrichten (Autarkie-Sicherheit)

Diese Anleitung führt Schritt für Schritt durch die sichere Ersteinrichtung einer
InselHort-Box. Sie richtet sich an die IT-Person, die die Box einrichtet, und an den
Betreiber, der dabei sein muss: **Passphrase und 2FA-Gerät gehören dem Betreiber**,
nicht der IT-Person. Alles, was an 230 V angeschlossen oder verändert wird (Batterie/USV,
Wechselrichter, Netzumschaltung, Solar), macht eine Elektrofachkraft; Software und
Firewall macht die IT-Person.

Was die Schutzebenen bedeuten und wie der Alltag aussieht, steht in
[Autarkie-Box: Sicherheit im Alltag](../user-guide/autarkie-sicherheit.md). Das
[Wiederherstellungsblatt](../user-guide/wiederherstellungsblatt.md) (eigene Seite zum
Drucken) füllen Sie während der Einrichtung aus.

**Reihenfolge einhalten.** Die Plattenverschlüsselung kommt zuerst: Was vorher auf
der Platte lag, bleibt ggf. als Rest lesbar. Das Betreiber-2FA kommt vor dem Datentresor,
damit der Tresor von Anfang an daran gebunden ist.

## Vorbereitung

- Die Box läuft mit installiertem InselHort (`jarvis --help` funktioniert).
- Ein Telefon mit Authenticator-App (zeitbasierte Codes, 6 Stellen, 30 Sekunden).
- Ausdruck des Wiederherstellungsblatts und ein Stift.
- Richtige Uhrzeit und Zeitzone an der Box. Falsche Uhr = abgelehnte 2FA-Codes.
- Administratorrechte für Schritt 1 und 7.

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

!!! warning "Selbst entsperrende Platte schützt nicht vor Diebstahl der Box"
    BitLocker mit TPM **ohne PIN** entsperrt sich beim Einschalten von selbst. Das hilft,
    wenn jemand nur die Platte ausbaut, nicht beim Diebstahl der ganzen Box. Richten Sie
    eine Start-PIN ein (LUKS: Passphrase beim Start statt TPM). Nach einem Stromausfall
    liegen die Daten bis zum nächsten Serverstart im Klartext auf der Platte; in dieser
    Zeit ist das der einzige Schutz.

Prüfen, ob InselHort die Verschlüsselung erkennt:

```bash
jarvis datalock status
```

In der Zeile `Plattenverschlüsselung:` sollte „aktiv“ stehen („inaktiv“ = nicht
verschlüsselt). Die Prüfung braucht Administratorrechte; ohne sie meldet die Box „nicht
feststellbar“, das ist kein Beweis für unverschlüsselt. Geprüft wird nur das
Systemlaufwerk. Liegen Daten auf einem zweiten Laufwerk, prüfen Sie es selbst.

!!! warning "Ungeprüfte Stellen"
    Ob die Prüfung eine nur *ausgesetzte* BitLocker-Verschlüsselung („Schutz ausgesetzt“)
    erkennt, ist nicht verifiziert. Das Format der deutschen `manage-bde`-Ausgabe ist
    ebenfalls nicht verifiziert. Kontrollieren Sie den Zustand zusätzlich in Windows
    (`manage-bde -status C:`).

## 2. 2FA für den Betreiber einrichten

Der Betreiber hat ein eigenes 2FA-Geheimnis (nicht das eines Login-Benutzers). Es gilt
für Netzfreigaben, gesperrte Werkzeuge und das Entsperren auf anderer Hardware:

```bash
jarvis restricted-tools setup
```

Die Box zeigt ein Geheimnis. In der Authenticator-App ein Konto manuell hinzufügen
(zeitbasiert, 6 Stellen), das Geheimnis eintippen und den aktuellen Code eingeben.
Danach erscheinen **10 Wiederherstellungscodes, nur dieses eine Mal**: sofort auf das
[Wiederherstellungsblatt](../user-guide/wiederherstellungsblatt.md) übertragen.
Idealerweise macht der Betreiber diesen Schritt selbst mit seinem Telefon.

## 3. Datentresor einrichten

```bash
jarvis datalock init
```

Die Box fragt zweimal nach einer neuen Passphrase. Wählen Sie einen langen Satz, den nur
der Betreiber kennt. Ohne Passphrase sind gesperrte Daten verloren; auf dem Blatt steht nur
ein Hinweis darauf oder ein getrennt verwahrter Zettel.

Hinweise:

- `init` verschlüsselt noch nichts. Gesperrt wird erst mit `jarvis datalock lock`.
- Eine leere Passphrase lehnt die Box ab. Ein vorhandener Tresor wird nie überschrieben.
- Was verschlüsselt wird und was nicht:
  [Umfang des Tresors](../user-guide/autarkie-sicherheit.md#was-der-tresor-umfasst).
- Meldet die Box „2FA ist noch nicht eingerichtet“, haben Sie Schritt 2 ausgelassen.
  Holen Sie ihn nach und führen Sie danach Schritt 4 aus.
- Nach einem vernichteten Schlüssel oder mit alten `.enc`-Dateien geht nur
  `jarvis datalock init --neu-anlegen`; die Box verlangt dazu den Satz
  `ICH WEISS, DASS ALTE DATEN UNBRAUCHBAR BLEIBEN`. Alte Daten bleiben unbrauchbar.

**Sicherung der Schlüsseldatei (Pflicht).** `datalock-key.json` im Konfigurationsordner
enthält den mit der Passphrase verpackten Tresor-Schlüssel. Geht die Datei verloren oder
wird beschädigt, sind alle `.enc`-Dateien auch mit der richtigen Passphrase weg. Kopieren
Sie sie jetzt auf einen Datenträger, der nicht an der Box hängt (USB-Stick im Tresor). Die
Kopie ist nur mit der Passphrase brauchbar. Tragen Sie den Ort auf dem Wiederherstellungsblatt
ein.

## 4. Sperren und Entsperren einmal üben (Pflicht)

Der Server darf dabei nicht laufen; `lock` lehnt sonst ab. Meldet `status`
„TEILWEISE GESPERRT“, hält ein Programm noch Dateien offen: beenden und `lock` wiederholen.

```bash
jarvis datalock lock
jarvis datalock status
jarvis datalock unlock
```

Dieser Durchlauf ist mehr als ein Test: Das 2FA-Geheimnis des Betreibers (`totp_sha256`)
wird erst beim nächsten erfolgreichen `unlock` in den Tresor eingetragen, wenn es bei
`init` noch nicht eingerichtet war. Danach zeigt `jarvis datalock status` `Host: gebunden`.
**Das beweist nur die Bindung an die Hardware, nicht an das 2FA.** Einen Anzeigewert
für die 2FA-Bindung gibt es nicht. Ersetzt `unlock` eine ältere 2FA-Bindung, meldet es das. Nach einer späteren Zurücksetzung des Betreiber-2FA: siehe
[Verlorenes 2FA-Gerät](../user-guide/autarkie-sicherheit.md#verlorenes-2fa-gerat).

Kopieren Sie `datalock-key.json` nach diesem Durchlauf erneut (die Datei hat sich ggf.
geändert).

## 5. Login-Benutzer anlegen

Für jede Person, die die Oberfläche nutzt, einen eigenen Benutzer anlegen. Der Name darf
nur Kleinbuchstaben, Ziffern, Punkt, Unterstrich und Bindestrich enthalten (1 bis
32 Zeichen, keine Großbuchstaben, keine Leerzeichen):

```bash
jarvis auth-user create anna
```

Das Passwort hat mindestens 12 Zeichen. Danach den Zwei-Faktor-Code einrichten:

```bash
jarvis auth-user setup-2fa anna
```

Ablauf wie in Schritt 2, mit **eigenem Geheimnis** je Benutzer. Die Wiederherstellungscodes
erscheinen nur einmal: aufschreiben (je Benutzer ein eigenes Blatt), dann das
Terminalfenster schließen.

Passwort später ändern:

```bash
jarvis auth-user set-password anna
```

Sitzungen, die schon laufen, bleiben bis zum Ablauf gültig. Zum sofortigen Beenden den
Server neu starten.

## 6. Schalter in der Konfiguration

**Vorher Modelle laden** (`ollama pull …` oder über die Oberfläche): Mit dem Netzwächter
gelingt das nur noch nach einer Freigabe.

Alle Schalter stehen in `config.toml` (Konfigurationsordner). **Tragen Sie die Zeilen in
die Abschnitte ein, die dort schon vorhanden sind.** Ein zweiter `[security]`-Abschnitt
oder doppelte Schlüssel machen die Datei ungültig, der Server startet dann nicht.

Unter `[security]`:

```toml
idle_lock_minutes = 30           # Minuten ohne Nutzung bis zur Auto-Sperre (Standard 30), 0 = aus
lock_on_exit = true              # auch nach Strg+C und 'jarvis stop' sperren (Standard false)
require_disk_encryption = true   # Server startet nur mit nachgewiesener Plattenverschlüsselung (Standard false)
block_egress = true              # Netzwächter (Standard false!), siehe Schritt 7
```

Unter `[security.login]`:

```toml
enabled = true        # Standard false
session_hours = 8
idle_minutes = 30
```

Eine Beispieldatei mit genau diesen Schaltern liegt unter
`configs/openjarvis/examples/autarkie-box.toml`. Nach den Änderungen den Server neu starten.

- **Netzwächter:** Ohne `block_egress = true` gibt es **keinen** Netzwächter.
- **Plattenverschlüsselung:** Auch „nicht feststellbar“ gilt als Fehlschlag, der Server
  startet dann nicht. Unter Windows braucht die Prüfung Administratorrechte; die
  mitgelieferte Windows-Aufgabe (`deploy/windows/jarvis-service.ps1`) läuft ohne sie. In
  diesem Fall die Verschlüsselung selbst kontrollieren (`manage-bde -status C:`) und dann
  `allow_unknown_disk_encryption = true` setzen. Eine nachweislich unverschlüsselte Platte
  bleibt auch damit gesperrt.
- **Sperren beim Beenden:** Mit `lock_on_exit = true` braucht jeder Neustart vorher
  `jarvis datalock unlock`. Ein Start, der vorher scheitert (z. B. weil Ollama nicht
  läuft), sperrt nicht.
- **Login:** Mit eingeschaltetem Login darf der Server auch an andere Adressen als
  Loopback gebunden werden (z. B. `jarvis serve --host 0.0.0.0`). Ohne Login oder
  API-Schlüssel bricht `jarvis serve` in diesem Fall ab. Der Login verwendet das Cookie
  `oj_session` und einen CSRF-Header; hinter einem Reverse-Proxy müssen beide
  durchgereicht werden (siehe [API-Server](api-server.md#running-behind-a-reverse-proxy)).
- **Auto-Sperre:** Sie setzt einen eingerichteten Tresor voraus; ohne Tresor läuft der
  Server weiter. Danach muss jemand mit der Passphrase `jarvis datalock unlock` ausführen
  und `jarvis serve` neu starten. Was als Nutzung zählt, steht in der
  [Anleitung](../user-guide/autarkie-sicherheit.md#daten-sperren-und-entsperren). Testen Sie
  sie einmal mit `idle_lock_minutes = 2`. Kann `server-running.json` im
  Konfigurationsordner nicht geschrieben werden, startet `jarvis serve` bei
  eingerichtetem Tresor nicht.

Optional: Schlüsselvernichtung nach Fehlversuchen. Das ist endgültig; Hinweise stehen
unter [Crypto-Erase](../user-guide/autarkie-sicherheit.md#crypto-erase-optional).

```bash
jarvis datalock crypto-erase --nach 10
```

## 7. Netz sperren

Zwei Schichten, beide nötig. Die harte Grenze ist die Firewall (b): Programme, die der
Server startet (MCP-Server, Kanal-Brücken, Shell- und Code-Werkzeuge), und Ollama laufen
am Netzwächter (a) vorbei.

**a) Netzwächter (Software).** Er ist erst aktiv, wenn `block_egress = true` gesetzt und
der Server neu gestartet ist. Dann verbietet der Server jede Verbindung ins Internet
außer Loopback (das lokale Ollama läuft weiter). Prüfen:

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
falscher Uhr schlagen 2FA-Codes fehl). Unter Linux gelten die Regeln ohne `--persist` nur
bis zum Neustart; mit `--apply --persist` legt das Skript eine Regeldatei und einen
systemd-Dienst an, der sie vor dem Netz lädt. Die Windows-Regeln bleiben von sich aus
bestehen. Zum Anwenden `-Apply` (Windows) bzw. `--apply`
(Linux) anhängen, zum Entfernen `-Remove` bzw. `--remove`.

!!! danger "Die Skripte wurden nie mit Anwendung getestet"
    Die Firewall-Skripte sind ausschließlich im Trockenlauf geprüft. Sie wurden
    **bisher auf keinem System angewendet.** Ein Fehler kann die Box vom Netz abschneiden
    oder die Sperre unwirksam lassen. Die IT-Person testet sie vor dem Einsatz an einer
    Box, auf die sie notfalls direkt zugreifen kann.

!!! warning "Das Büronetz ist mitgesperrt"
    **Windows:** Das Skript blockiert allen ausgehenden IP-Verkehr (IPv4 und IPv6; TCP, UDP, ICMP) außer
    Loopback, auch ins Büronetz. Ausgenommen sind nur DHCP, NTP und die mit `-AllowDns`
    genannten Server. Wer die Box mit `jarvis serve --host 0.0.0.0` aus dem Büronetz
    erreichen will, kann daran scheitern; ob Antworten auf eingehende Verbindungen
    durchgehen, ist **ungetestet**. Das Skript müsste dann um eine Ausnahme für das
    Büronetz erweitert werden. **Linux:** Das nftables-Skript lässt bereits bestehende
    Verbindungen zu (`established,related`), verhält sich also anders; neue
    Verbindungen der Box ins Büronetz sind aber auch dort gesperrt.

    Testen Sie nach dem Anwenden: (1) Zugriff aus dem Büronetz, (2) Aufruf einer
    Internetadresse von der Box scheitert, (3) `-Remove` / `--remove` stellt den alten
    Zustand wieder her. Scheitert (1) unter Windows, ist das **kein Fehler der
    Einrichtung**, sondern durch das Skript bedingt.

Nur bei Bedarf freigeben (Einzelheiten im
[Alltagsleitfaden](../user-guide/autarkie-sicherheit.md#das-netz-freigeben-selten)):

```bash
jarvis egress allow beispiel.example --hours 1
jarvis egress revoke
```

Die Software-Freigabe öffnet die OS-Firewall nicht. Sind die Firewall-Skripte aktiv, muss
die IT-Person sie für diese Zeit anpassen oder das Modell vorab auf einem anderen Rechner
laden und per Datenträger übertragen.

## Betrieb als Dienst (ungetestet)

Die Vorlagen unter `deploy/` sind auf die Auto-Sperre abgestimmt, wurden damit aber
**noch nicht auf einem echten System geprüft**:

- **Nach Auto-Sperre oder sauberem Ende** (Exit-Code 0) startet der Dienst nicht von selbst
  neu. Entsperren, dann den Dienst starten, z. B. unter Linux:
  `sudo -u openjarvis HOME=/opt/openjarvis /opt/openjarvis/.venv/bin/jarvis datalock unlock`
  und `sudo systemctl start openjarvis`. `datalock` immer als der Benutzer ausführen,
  unter dem der Server läuft.
- **Nach Absturz oder Stromausfall** sperrt der neu gestartete Dienst die Daten und
  verweigert den Start. systemd und launchd versuchen es weiter und laufen nach dem
  Entsperren von selbst an; die Windows-Aufgabe gibt nach drei Versuchen auf
  (`Start-ScheduledTask -TaskName OpenJarvis`).
- **Ältere launchd-Vorlage:** `KeepAlive` stand auf `true` und startete den Server auch nach
  der Auto-Sperre neu. Bitte die neue Datei übernehmen.

## 8. Abnahme

Mit dem Betreiber gemeinsam abhaken:

- [ ] Plattenverschlüsselung aktiv, Wiederherstellungsschlüssel auf dem Wiederherstellungsblatt
- [ ] Betreiber-2FA eingerichtet, Wiederherstellungscodes auf dem Blatt (Schritt 2)
- [ ] Tresor: `lock` und `unlock` einmal ausgeführt, Daten lesbar (Schritt 4)
- [ ] Kopie von `datalock-key.json` an einem Ort außerhalb der Box, Ort auf dem Blatt
- [ ] Passphrase (Hinweis) und Blatt liegen getrennt von der Box
- [ ] Login mit 2FA getestet; ein falscher Code wird abgelehnt
- [ ] `block_egress = true` gesetzt, `jarvis egress status`: kein Ausgang; Zugriff auf eine Internetseite aus dem Serverprozess scheitert
- [ ] Firewall-Skripte von der IT-Person getestet (oder bewusst nicht eingesetzt)
- [ ] Platte entsperrt sich beim Einschalten nicht von selbst (PIN oder Passphrase)
- [ ] `lock_on_exit = true` gesetzt; nach dem Beenden zeigt `status` „GESPERRT“
- [ ] Auto-Sperre einmal mit kurzer Zeit ausprobiert
- [ ] Elektrofachkraft und IT-Person stehen auf dem Wiederherstellungsblatt

## Bekannte Grenzen

Vollständige Liste und Erklärungen im
[Alltagsleitfaden](../user-guide/autarkie-sicherheit.md#grenzen-was-die-box-nicht-leistet).
Kurz: Der Netzwächter greift nur im Server und ist standardmäßig aus, die Firewall-Skripte
sind ungetestet, die Host-Bindung ist eine Richtlinienprüfung ohne kryptografischen Schutz,
auf SSDs ist Überschreiben unzuverlässig, und gegen einen entsperrten, laufenden Rechner
mit Administratorzugriff hilft keine Software.
