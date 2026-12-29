# Kleinigkeiten nach Stufe 4

Stand: 29.12.2026. Grundlage sind `kleinigkeiten-stufe-1.md` bis `kleinigkeiten-stufe-3.md`.
Beim Abgleich mit dem Code zeigte sich, dass einige Punkte aus der Liste nach Stufe 1
schon behoben waren. Sie stehen unten, damit die Liste stimmt.

## Stufe 4: in diesem PR umgesetzt

1. Windows-Netzsperre: Alle IP-Protokolle außer TCP, UDP und ICMP werden jetzt gesperrt
   (GRE, ESP, SCTP, IGMP u. a.). Je Protokollnummer eine Regel, denn eine Regel „Any“
   würde auch die freigegebenen Ports treffen. Das entspricht der Standardsperre
   (`policy drop`) des nftables-Skripts unter Linux.
   Ehrliche Grenze: Das Skript ist wie die übrigen Firewall-Skripte nicht auf einem
   Windows-System angewendet worden. Der Trockenlauf listet jetzt rund 250 Zusatzregeln.

## Bereits erledigt (im Code geprüft, kein Eingriff nötig)

- Port-Bereiche der Windows-Firewall beginnen bei 1 (Stufe 2).
- Stale `totp_sha256` nach erneuter 2FA-Einrichtung auf demselben Host: `_unlock_all`
  übernimmt den aktuellen Hash bei jedem Entsperren (`datalock.py`).
- Lint E501 in `tests/security/test_disk_check.py`: `ruff check` ist grün.

## Bewusst zurückgestellt: braucht eine Entscheidung

Die Punkte aus `kleinigkeiten-stufe-3.md` bleiben unverändert offen. Ein Teil davon
hat einen Zielkonflikt, ein anderer braucht Tests auf echter Hardware.

- Entsperren: Ein verbrauchter TOTP-Code geht verloren, wenn später die Entschlüsselung
  scheitert. Die Prüfung kann nicht einfach nach hinten rutschen. Die 2FA muss vor dem
  Entschlüsseln stehen, sonst entsteht Klartext ohne bestätigten Zugang.
  Frage: Soll ein verbrauchter Code bei Fehlschlag zurückgegeben werden, oder bleibt die
  bisherige Reihenfolge?
- Crypto-Erase: Eine beschädigte Statusdatei schaltet den Schutz ab (fail-open).
  Frage: Soll sie fail-closed sein, also Löschbereitschaft annehmen, bis die Datei gelesen ist?
- Netzwächter, Dienstbetrieb, `-AllowDhcp` und MAC-Fallback in Containern: wie in Stufe 3.
