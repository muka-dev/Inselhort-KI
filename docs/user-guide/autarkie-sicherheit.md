# Autarkie-Box: Sicherheit im Alltag

Diese Seite richtet sich an alle, die eine InselHort-Box betreiben: Praxis, Kanzlei,
Handwerksbetrieb, Verwaltung. Sie erklärt, was die Box schützt, was Sie im Alltag tun
müssen und wo der Schutz endet. Die technische Einrichtung steht in
[Box einrichten](../deployment/box-einrichtung.md).

## Was die Box schützt

Die Box gibt Ihre Daten nicht ins Internet. Sie sind zusätzlich in fünf Ebenen
gesichert. Jede Ebene deckt einen anderen Fall ab:

| Ebene | Maßnahme | Schützt, wenn … |
|---|---|---|
| 1 Gerät | Vollplattenverschlüsselung (BitLocker, LUKS, FileVault) | die Platte ausgebaut oder die Box gestohlen wird |
| 2 Daten | Datentresor: alle Datenbanken der Box liegen verschlüsselt (AES-256-GCM), der Schlüssel kommt aus Ihrer Passphrase | jemand Zugriff auf die Dateien hat, ohne die Passphrase zu kennen |
| 3 Zugang | Anmeldung mit Passwort und Zwei-Faktor-Code, kurze Sitzungen, Sperre nach Fehlversuchen | jemand im selben Netz oder vor dem Bildschirm sitzt |
| 4 Netz | Standardmäßig kein Ausgang ins Internet; Freigabe nur befristet und mit 2FA-Code | Software oder ein Modell Daten nach draußen senden will |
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

**Automatische Sperre:** Nach 30 Minuten ohne Anfrage (`idle_lock_minutes`, `0` = aus)
fährt der Server herunter und sperrt die Daten. Danach muss jemand mit der Passphrase
entsperren und den Server neu starten. Ob ein Fehler beim Sperren aufgetreten ist,
steht unter `jarvis datalock status`.

Eine **falsche Passphrase** ändert nichts an den Dateien. Sie bleiben verschlüsselt.

### Das Netz freigeben (selten)

Die Box ist so eingestellt, dass nichts nach draußen darf (`block_egress = true`).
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
[Box einrichten](../deployment/box-einrichtung.md#6-2fa-fur-den-betreiber-einrichten) beschrieben.

## Wiederherstellungsblatt

Ohne Passphrase sind gesperrte Daten **nicht wiederherstellbar**. Es gibt keine
Hintertür. Drucken Sie dieses Blatt aus, füllen Sie es von Hand aus und bewahren
Sie es **getrennt von der Box** auf (Tresor, Schließfach, versiegelter Umschlag beim
Steuerberater oder Notar). Nicht in einer Datei auf der Box und nicht im selben Schrank.

---

**Wiederherstellungsblatt InselHort-Box**

Gerät / Standort der Box: ______________________________________________

Eingerichtet am (Datum): ____ . ____ . ________

Eingerichtet von: ______________________________________________

**1. Passphrase des Datentresors**

☐ Passphrase ist notiert: ______________________________________________

☐ Sie ist bei einer zweiten, vertrauenswürdigen Person hinterlegt (Name): ____________

**2. Wiederherstellungscodes für den Betreiber-2FA** (jeder Code gilt einmal)

| Nr. | Code | benutzt am |
|---|---|---|
| 1 | ____________________ | ____________ |
| 2 | ____________________ | ____________ |
| 3 | ____________________ | ____________ |
| 4 | ____________________ | ____________ |
| 5 | ____________________ | ____________ |
| 6 | ____________________ | ____________ |
| 7 | ____________________ | ____________ |
| 8 | ____________________ | ____________ |
| 9 | ____________________ | ____________ |
| 10 | ____________________ | ____________ |

**3. Wiederherstellungscodes der Login-Benutzer** (je Benutzer eine eigene Liste, Rückseite verwenden)

Benutzer: ______________  ☐ Liste liegt bei

**4. Aufbewahrung**

Ort dieses Blatts: ______________________________________________

Wer hat Zugang: ______________________________________________

Letzte Kontrolle (Blatt noch lesbar und vollständig): ____ . ____ . ________

**5. Zuständige Elektrofachkraft / IT**

Name: ______________________  Telefon: ______________________

Firma: ______________________  E-Mail: ______________________

**6. Crypto-Erase**

☐ aus  ☐ ein, nach ____ falschen Passphrasen (dann sind die Daten ohne dieses Blatt für immer verloren)

---

## Umzug der Box

Ein Umzug im selben Raum (anderer Platz, anderer Stromkreis) braucht nichts Besonderes.
Anders ist es, wenn die Box **auf anderer Hardware** läuft, etwa nach einem
Geräteaustausch, mit einem neu installierten System oder an einem anderen Standort mit
anderem Rechner.

1. Server stoppen und die Daten sperren: `jarvis datalock lock`
2. Plattenverschlüsselung des neuen Geräts prüfen, bevor Daten darauf liegen
   (siehe [Box einrichten](../deployment/box-einrichtung.md#1-plattenverschlusselung-einschalten)).
3. Das Konfigurationsverzeichnis (`~/.openjarvis`) samt gesperrter Daten übertragen.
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
2. Haben Sie keinen Code mehr, muss die Elektrofachkraft/IT das 2FA des Benutzers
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
3. Beim Umzug auf **neue Hardware** passt das neue Geheimnis nicht mehr zum Tresor.
   Dann hilft nur der Notfallweg unten.

**Notfallweg (Konfigurationsordner verloren oder Neuinstallation, Passphrase bekannt):**
Die Elektrofachkraft/IT entfernt in `datalock-key.json` die beiden Felder `host_fp`
und `totp_sha256` von Hand. Der nächste `jarvis datalock unlock` bindet die Box
neu. Das geht nur mit der Passphrase. Dieser Weg ist bewusst Handarbeit.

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
  `jarvis datalock init --neu-anlegen`; alte Daten bleiben unbrauchbar.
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
  Journaling-Dateisystemen nicht verlässlich. Deshalb ist Ebene 1 (Vollplatten­
  verschlüsselung) Pflicht und Ebene 2 nur die Ergänzung.
- **Crypto-Erase ist endgültig.** Ohne Passphrase gibt es keinen Weg zurück.
- **Host-Bindung ist eine Richtlinienprüfung, kein kryptografischer Schutz.** Wer
  Plattenabbild und Passphrase hat, kann die Schlüsseldatei ändern. Geklonte Systeme
  teilen sich dieselbe Maschinen-ID und gelten als dieselbe Hardware. Zweck ist, bei
  Umzug den zweiten Faktor zu verlangen und eine Spur zu hinterlassen.
- **Netzwächter nur im Server:** Er greift im Prozess `jarvis serve`. Befehle wie
  `jarvis ask` und `jarvis chat` laufen **ohne** Wächter. Die harte Sperre des
  Betriebssystems (Firewall-Skripte) ist deshalb nötig; siehe
  [Box einrichten](../deployment/box-einrichtung.md#5-netz-sperren).
- **Firewall-Skripte ungetestet:** `deploy/windows/egress-firewall.ps1` und
  `deploy/systemd/egress-nft.sh` laufen ohne `-Apply` bzw. `--apply` nur als Trockenlauf.
  Sie wurden bisher **nie** mit Anwendung getestet. Lassen Sie sie von der Elektrofachkraft
  oder IT prüfen und testen, bevor Sie sich darauf verlassen.
- **Kommandozeile und SDK:** Chat über CLI oder Python-SDK nutzt die Wissensdatenbank
  der Box nicht. Quellenangaben und Dateisuche gibt es nur über den Server.
- **BitLocker „ausgesetzt“:** Ob die Box den Zustand „Schutz ausgesetzt“ erkennt, ist
  unverifiziert. Die Prüfung liest die Ausgabe von `manage-bde`; für deutsche
  Windows-Versionen ist das Format nicht geprüft. Kontrollieren Sie den Zustand
  zusätzlich in Windows selbst. Gleiches gilt für Datenlaufwerke außer dem
  Systemlaufwerk.
- **Auto-Sperre:** Der Ablauf von „Leerlauf bis gesperrte Daten“ ist bisher nur
  in Einzeltests geprüft, nicht im Gesamtbetrieb. Prüfen Sie ihn nach der
  Einrichtung einmal mit kurzer Zeit (z. B. `idle_lock_minutes = 2`).
- **Mensch:** Weitergegebene Passphrasen, Codes im Klartext auf der Box und
  Haftnotizen am Bildschirm hebeln alles aus.
