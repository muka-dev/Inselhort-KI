# Autarkie-Box: Sicherheit im Alltag

Diese Seite richtet sich an alle, die eine InselHort-Box betreiben: Praxis, Kanzlei,
Handwerksbetrieb, Verwaltung. Sie erklärt, was die Box schützt, was Sie im Alltag tun
müssen und wo der Schutz endet. Die technische Einrichtung steht in
[Box einrichten](../deployment/box-einrichtung.md).

## Was die Box schützt

Die Box ist darauf ausgelegt, Ihre Daten nicht ins Internet zu geben, und schützt sie
in fünf Ebenen. Jede Ebene deckt einen anderen Fall ab. **Die Ebenen gelten erst, wenn
Sie sie nach [Box einrichten](../deployment/box-einrichtung.md) eingeschaltet haben.**
Insbesondere der Netzwächter ist in einer Standardinstallation **aus**
(`block_egress = false`).

| Ebene | Maßnahme | Schützt, wenn … |
|---|---|---|
| 1 Gerät | Vollplattenverschlüsselung (BitLocker, LUKS, FileVault) | die Platte ausgebaut oder die Box gestohlen wird |
| 2 Daten | Datentresor: alle Datenbanken der Box liegen verschlüsselt (AES-256-GCM), der Schlüssel kommt aus Ihrer Passphrase | jemand Zugriff auf die Dateien hat, ohne die Passphrase zu kennen |
| 3 Zugang | Anmeldung mit Passwort und Zwei-Faktor-Code, kurze Sitzungen, Sperre nach Fehlversuchen | jemand im selben Netz oder vor dem Bildschirm sitzt |
| 4 Netz | Nach dem Einschalten (`block_egress = true`) kein Ausgang ins Internet; Freigabe nur befristet und mit 2FA-Code | Software oder ein Modell Daten nach draußen senden will |
| 5 Umzug und Leerlauf | Auf anderer Hardware ist zusätzlich der 2FA-Code nötig; automatische Sperre bei Inaktivität; optional Schlüsselvernichtung nach Fehlversuchen | die Box transportiert, umgesteckt oder unbeaufsichtigt gelassen wird |

Ebene 1 ist Pflicht. Ebene 2 ergänzt sie, ersetzt sie aber nicht (Gründe unter
[Grenzen](#grenzen-was-die-box-nicht-leistet)).

## Täglicher Betrieb

### Anmelden

Mit eingeschaltetem Login (`[security.login] enabled = true`) zeigt die Oberfläche
zuerst eine Anmeldeseite. Sie geben Benutzername, Passwort und den 6-stelligen Code
Ihrer Authenticator-App ein. Die Sitzung läuft standardmäßig 8 Stunden und endet
früher, wenn 30 Minuten lang nichts geschieht (`session_hours`, `idle_minutes`).
Nach 5 falschen Eingaben ist die Anmeldung 5 Minuten gesperrt.

Der Code aus der App ändert sich alle 30 Sekunden. Ein bereits benutzter Code wird
nicht ein zweites Mal angenommen: Warten Sie bei einem Fehler auf den nächsten Code.

!!! note "Code wird abgelehnt, obwohl er stimmt"
    Dann geht meist die Uhr der Box falsch (Zeitumstellung, leere Pufferbatterie,
    gesperrter Zeitabgleich). Uhrzeit und Zeitzone der Box prüfen.

### Fragen stellen und Quellen

Antworten im Chat nennen die Dateien, aus denen sie stammen. Treffer, die nur
schwach zur Frage passen, werden nicht mehr als Kontext verwendet. Steht keine Quelle
dabei, hat die Box keine passende Datei gefunden und die Antwort stammt allein aus dem
Modell: dann besonders sorgfältig prüfen.

### Daten sperren und entsperren

Der Datentresor hat zwei Zustände. Den aktuellen zeigt:

```bash
jarvis datalock status
```

Die Ausgabe nennt `GESPERRT` oder `ENTSPERRT`, den Stand von Crypto-Erase, ob die Box
an diese Hardware gebunden ist und ob die Plattenverschlüsselung erkannt wird.

**Entsperren** (Server muss gestoppt sein, danach `jarvis serve` starten):

```bash
jarvis datalock unlock
```

Sie geben die Passphrase ein. Läuft die Box auf anderer Hardware als beim Einrichten,
fragt sie zusätzlich den 2FA-Code ab. Ein Wiederherstellungscode wird dort ebenfalls
angenommen. Der Server startet nicht, solange die Daten gesperrt sind.

**Sperren** (ohne Passphrase, Server vorher beenden):

```bash
jarvis datalock lock
```

**Automatische Sperre:** Nach 30 Minuten ohne Anfrage (`idle_lock_minutes`, Standard
bereits 30, `0` = aus; setzt einen eingerichteten Tresor voraus)
fährt der Server herunter und sperrt die Daten. Danach muss jemand mit der Passphrase
entsperren und den Server neu starten. Ob ein Fehler beim Sperren aufgetreten ist,
steht unter `jarvis datalock status`.

Eine **falsche Passphrase** ändert nichts an den Dateien. Sie bleiben verschlüsselt.

### Das Netz freigeben (selten)

Der Netzwächter sperrt alles nach draußen, **sobald `block_egress = true` gesetzt ist**.
Der Standard ist `false`; die Beispielkonfiguration `autarkie-box.toml` setzt es auf `true`.
Wenn Sie ausnahmsweise etwas brauchen, z. B. ein Modell herunterladen:

```bash
jarvis egress allow huggingface.co --hours 1
```

Die Box verlangt den Satz `ICH ERLAUBE DATENVERKEHR NACH DRAUSSEN` und einen aktuellen
2FA-Code. Die Freigabe gilt für genau diesen Host (keine Subdomains) und höchstens
24 Stunden. Weitere Befehle:

```bash
jarvis egress status          # was ist gerade freigegeben
jarvis egress revoke          # alles sofort zurücknehmen (kein Code nötig)
jarvis egress log --limit 50  # erlaubte und blockierte Verbindungsversuche
```

Blockierte Versuche im Protokoll sind kein Alarm, aber einen Blick wert: Sie zeigen,
was die Software nach draußen schicken wollte.

### Gesperrte Werkzeuge

Werkzeuge, mit denen das Modell Befehle ausführen oder Dateien ändern kann, sind aus
und nur befristet mit 2FA-Code freizugeben. Die einmalige Einrichtung des
2FA-Codes für Betreiberaktionen (`jarvis restricted-tools setup`) ist in
[Box einrichten](../deployment/box-einrichtung.md#2-2fa-fur-den-betreiber-einrichten) beschrieben.

## Wiederherstellungsblatt

Ohne Passphrase sind gesperrte Daten **nicht wiederherstellbar**. Es gibt keine
Hintertür. Auch die Schlüsseldatei `datalock-key.json` ist unersetzlich: Geht sie
verloren, sind die verschlüsselten Dateien selbst mit der richtigen Passphrase weg.

Das [Wiederherstellungsblatt](wiederherstellungsblatt.md) ist eine eigene Seite zum
Ausdrucken. Füllen Sie es von Hand aus und bewahren Sie es **getrennt von der Box**
auf (Tresor, Schließfach, versiegelter Umschlag beim Steuerberater oder Notar). Nicht
als Datei auf der Box und nicht im selben Schrank. Die Passphrase selbst gehört nicht
auf das Blatt, wenn Sie sie sich sicher merken können; dann genügt ein Hinweis.
Sonst notieren Sie sie getrennt vom Blatt.

**Sicherung der Schlüsseldatei:** Kopieren Sie `datalock-key.json` nach dem Einrichten
auf einen Datenträger, der nicht an der Box hängt (USB-Stick im Tresor). Die Kopie ist
nur mit der Passphrase brauchbar, aber sie ist die einzige Rettung bei einem
Plattenschaden. Den Ort der Kopie tragen Sie auf dem Blatt ein. Nach einem
Passphrasenwechsel oder einem Umzug (die Datei ändert sich) neu kopieren.

## Umzug der Box

Ein Umzug im selben Raum (anderer Platz, anderer Stromkreis) braucht nichts Besonderes.
Anders ist es, wenn die Box **auf anderer Hardware** läuft, etwa nach einem
Geräteaustausch, mit einem neu installierten System oder an einem anderen Standort mit
anderem Rechner.

1. Server stoppen und die Daten sperren: `jarvis datalock lock`
2. Plattenverschlüsselung des neuen Geräts prüfen, bevor Daten darauf liegen
   (siehe [Box einrichten](../deployment/box-einrichtung.md#1-plattenverschlusselung-einschalten)).
3. Eine Kopie von `datalock-key.json` an einen sicheren Ort legen (siehe oben). Dann das
   Konfigurationsverzeichnis (`~/.openjarvis`) samt gesperrter Daten übertragen.
   Es enthält die Schlüsseldatei `datalock-key.json` und die 2FA-Dateien. Die
   übertragenen Dateien sind selbst verschlüsselt, die Übertragung trotzdem nur über
   Datenträger oder ein internes Netz.
4. Auf dem neuen Gerät entsperren: `jarvis datalock unlock`. Die Box meldet, dass sie
   auf anderer Hardware läuft, und verlangt zusätzlich den 2FA-Code (oder einen
   Wiederherstellungscode). Danach ist sie an das neue Gerät gebunden; das
   Protokoll dazu steht in `hostbind.log`.
5. Netzfreigaben, Login und `jarvis datalock status` prüfen. Altes Gerät sicher
   löschen oder die Platte vernichten.

Fordert eine Box beim Entsperren unerwartet den 2FA-Code, obwohl nichts umgezogen
wurde: Das ist der Zweck der Prüfung. Fragen Sie nach, wer die Box bewegt hat.

## Verlorenes 2FA-Gerät

**Login-Benutzer (Authenticator-App weg):**

1. Mit einem Wiederherstellungscode anmelden. Der Code gilt einmal und steht im Feld
   für den 2FA-Code.
2. Haben Sie keinen Code mehr, muss die IT-Person das 2FA des Benutzers
   zurücksetzen: Datei `totp-<benutzername>.json` im Konfigurationsordner bewusst
   löschen und `jarvis auth-user setup-2fa <benutzername>` neu ausführen. Neue
   Wiederherstellungscodes aufschreiben, alte Zettel vernichten.
3. Wer das kann, hat Zugriff auf den Server. Die Zurücksetzung ist deshalb eine
   Betreiberaktion, nichts für den Benutzer selbst.

**Betreiber-2FA** (für Netzfreigaben, gesperrte Werkzeuge, Umzug):

1. Ein Wiederherstellungscode vom Wiederherstellungsblatt ersetzt den 2FA-Code. Er ist
   einmalig.
2. Ohne Codes: Datei `restricted-tools-2fa.json` bewusst löschen und
   `jarvis restricted-tools setup` neu ausführen. Danach neue Codes drucken.
3. Der Tresor merkt sich einen Fingerabdruck des alten Geheimnisses (`totp_sha256`).
   Nach einer Zurücksetzung passt das neue Geheimnis nicht mehr dazu. Auf der **bisherigen**
   Hardware stört das nicht. Bei einem späteren Umzug auf **neue Hardware** hilft dann
   nur der Notfallweg unten.

**Notfallweg (Konfigurationsordner verloren oder Neuinstallation):**
Die IT-Person macht zuerst eine Kopie von `datalock-key.json` und entfernt dann in der
Datei die beiden Felder `host_fp` und `totp_sha256` von Hand (ein Tippfehler im JSON
macht die Datei unbrauchbar, darum die Kopie). Das Bearbeiten selbst braucht keine
Passphrase; ohne sie lässt sich der Tresor aber danach nicht entsperren. Der nächste
`jarvis datalock unlock` bindet die Box neu. Das ist eine reine Richtlinienprüfung:
Wer Platte, Passphrase und Dateizugriff hat, kann denselben Weg gehen. Er ist bewusst
Handarbeit. Dieser Weg schreibt keinen Eintrag in `hostbind.log`: Erst spätere
Umzüge werden wieder protokolliert.

**Passphrase verloren:** Es gibt keinen Weg zurück. Die Daten sind weg. Bei
eingeschaltetem Crypto-Erase gilt das schon nach den eingestellten Fehlversuchen.

## Crypto-Erase (optional)

Standardmäßig aus. Eingeschaltet vernichtet die Box den Schlüssel nach 3 bis 20 falschen
Passphrasen in Folge. Die verschlüsselten Dateien bleiben, sind aber nutzlos.

```bash
jarvis datalock crypto-erase --nach 10   # einschalten (Satz + Passphrase nötig)
jarvis datalock crypto-erase --nach 0    # ausschalten
```

- Es zählen nur falsche **Passphrasen**. Falsche 2FA-Codes und die Ablehnung wegen
  anderer Hardware zählen nicht, damit niemand mit einem gestohlenen Telefon die Daten
  löschen kann.
- Eine richtige Passphrase setzt den Zähler zurück.
- Wirkung ist endgültig. Ein neuer Tresor danach braucht
  `jarvis datalock init --neu-anlegen`; die Box verlangt dazu den Satz
  `ICH WEISS, DASS ALTE DATEN UNBRAUCHBAR BLEIBEN`. Alte Daten bleiben unbrauchbar.
- Stellen Sie nur ein, wenn Passphrase und Wiederherstellungsblatt sicher aufbewahrt
  sind und niemand die Passphrase oft vertippt.
- Ist die Zustandsdatei `datalock-state.json` beschädigt, ist Crypto-Erase außer
  Funktion. Prüfen Sie nach einem Stromausfall oder Plattenfehler mit
  `jarvis datalock status`, ob die Einstellung noch gilt.

## Grenzen: Was die Box nicht leistet

Ehrlich gesagt, damit Sie die Box richtig einsetzen:

- **Laufende, entsperrte Box mit Administratorzugriff:** Dagegen schützt keine Software.
  Wer als Administrator an der entsperrten Box sitzt, sieht die Daten. Sperren Sie die
  Box, wenn niemand sie braucht; die Auto-Sperre hilft dabei.
- **SSDs:** Das Überschreiben von Klartext mit Nullen ist auf SSDs und
  Journaling-Dateisystemen nicht verlässlich. Deshalb ist Ebene 1
  (Vollplattenverschlüsselung) Pflicht und Ebene 2 nur die Ergänzung.
- **Crypto-Erase ist endgültig.** Ohne Passphrase gibt es keinen Weg zurück.
- **Host-Bindung ist eine Richtlinienprüfung, kein kryptografischer Schutz.** Wer
  Plattenabbild und Passphrase hat, kann die Schlüsseldatei ändern. Geklonte Systeme
  teilen sich dieselbe Maschinen-ID und gelten als dieselbe Hardware. Zweck ist, bei
  Umzug den zweiten Faktor zu verlangen und eine Spur zu hinterlassen.
- **Netzwächter nur im Server:** Er greift im Prozess `jarvis serve`. Befehle wie
  `jarvis ask` und `jarvis chat` laufen **ohne** Wächter. Die harte Sperre des
  Betriebssystems (Firewall-Skripte) ist deshalb nötig; siehe
  [Box einrichten](../deployment/box-einrichtung.md#7-netz-sperren).
- **Firewall-Skripte ungetestet:** `deploy/windows/egress-firewall.ps1` und
  `deploy/systemd/egress-nft.sh` laufen ohne `-Apply` bzw. `--apply` nur als Trockenlauf.
  Sie wurden bisher **nie** mit Anwendung getestet. Das Windows-Skript sperrt auch das Büronetz (nur DHCP, NTP und genannte DNS-Server sind ausgenommen); der Zugriff auf die Box aus dem Büronetz kann dadurch scheitern. Das nftables-Skript lässt bestehende Verbindungen zu. Lassen Sie sie von der IT-Person
  prüfen und testen, bevor Sie sich darauf verlassen.
- **Kommandozeile und SDK:** Chat über CLI oder Python-SDK nutzt die Wissensdatenbank
  der Box nicht. Quellenangaben und Dateisuche gibt es nur über den Server.
- **BitLocker „ausgesetzt“:** Ob die Box den Zustand „Schutz ausgesetzt“ erkennt, ist
  unverifiziert. Die Prüfung liest die Ausgabe von `manage-bde`; für deutsche
  Windows-Versionen ist das Format nicht geprüft (die Suche nach „Schutz aktiviert“
  ist ein Beispiel, nicht verifiziert). Kontrollieren Sie den Zustand
  zusätzlich in Windows selbst. Gleiches gilt für Datenlaufwerke außer dem
  Systemlaufwerk.
- **Auto-Sperre:** Der Ablauf „Leerlauf bis gesperrte Daten“ ist mit echtem
  `jarvis serve` (`idle_lock_minutes = 1`) geprüft: Der Server fährt nach der
  Leerlaufzeit herunter und der Tresor ist danach gesperrt, auch wenn ein fremdes
  Programm auf dem in der Konfiguration eingetragenen Port lauscht. Ob ein Server
  „wieder läuft“, entscheidet allein die Marke `server-running.json` (PID und
  Startzeit) bzw. der Daemon-Eintrag im selben Konfigurationsordner, nie ein
  Port. Läuft dort ein anderer OpenJarvis-Server, wird nicht gesperrt (geprüft).
  Nicht geprüft: Windows-Dienst/Neustart des Rechners mitten im Ablauf und
  Linux/macOS. Prüfen Sie den Ablauf nach der Einrichtung trotzdem einmal mit
  kurzer Zeit (z. B. `idle_lock_minutes = 2`). Kann `server-running.json` nicht
  geschrieben werden, startet `jarvis serve` bei eingerichtetem Tresor nicht.
- **Strom und Elektrik:** Alles, was an 230 V angeschlossen oder verändert wird
  (Batterie/USV, Wechselrichter, Netzumschaltung, Solar), macht eine Elektrofachkraft.
  Firewall, Software und Einrichtung macht die IT-Person. Die Dokumentation ersetzt
  keine elektrotechnische Abnahme.
- **Mensch:** Weitergegebene Passphrasen, Codes im Klartext auf der Box und
  Haftnotizen am Bildschirm hebeln alles aus.
