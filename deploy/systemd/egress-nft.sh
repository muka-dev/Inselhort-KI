#!/usr/bin/env bash
# InselHort: harte Netzsperre auf Betriebssystem-Ebene (nftables).
# Blockiert ausgehenden Verkehr, außer Loopback, bestehende Verbindungen,
# ICMPv6-Nachbarerkennung und DHCP (ohne die verliert die Box das LAN; beides
# trägt keine sinnvollen Nutzdaten nach draußen). Standard ist --dry-run.
#
#   egress-nft.sh [--dry-run]         Regeln anzeigen (Standard)
#   egress-nft.sh --apply             Regeln setzen (braucht root)
#   egress-nft.sh --remove            Regeln entfernen (braucht root)
# Optionen:
#   --persist               mit --apply: auch nach einem Neustart aktiv (eigene
#                           Regeldatei + systemd-Dienst); --remove räumt beides weg
#   --allow-dns IP[,IP...]  DNS (UDP/TCP 53) nur zu diesen Servern (z. B. Router)
#   --allow-ntp             NTP (UDP 123) erlauben; sonst driftet die Uhr
#   --allow-dhcp            (Standard, nur der Klarheit halber)
#   --no-dhcp               DHCP NICHT erlauben (feste IP)
set -euo pipefail

TABLE="inselhort_egress"
MODE="--dry-run"
DNS=""
NTP=0
DHCP=1
PERSIST=0
RULES_FILE="/etc/inselhort/egress.nft"
UNIT="inselhort-egress.service"
UNIT_FILE="/etc/systemd/system/${UNIT}"

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run|--apply|--remove) MODE="$1" ;;
    --allow-dns) shift; DNS="${1:-}" ;;
    --allow-ntp) NTP=1 ;;
    --persist) PERSIST=1 ;;
    --allow-dhcp) DHCP=1 ;;
    --no-dhcp) DHCP=0 ;;
    *) echo "Unbekannte Option: $1" >&2; exit 2 ;;
  esac
  shift
done

dns4=""; dns6=""
if [ -n "$DNS" ]; then
  IFS=',' read -ra LISTE <<< "$DNS"
  for ip in "${LISTE[@]}"; do
    [[ "$ip" =~ ^[0-9a-fA-F:.]+$ ]] || { echo "Ungültige DNS-Adresse: $ip" >&2; exit 2; }
    if [[ "$ip" == *:* ]]; then dns6+="${dns6:+, }$ip"; else dns4+="${dns4:+, }$ip"; fi
  done
fi

regeln() {
  echo "table inet ${TABLE} {"
  echo "  chain output {"
  echo "    type filter hook output priority 0; policy drop;"
  echo '    oifname "lo" accept'
  echo "    ct state established,related accept"
  echo "    # IPv6-Nachbarerkennung (sonst kein LAN)"
  echo "    icmpv6 type { nd-router-solicit, nd-router-advert, nd-neighbor-solicit, nd-neighbor-advert } accept"
  if [ "$DHCP" -eq 1 ]; then
    echo "    # DHCP"
    echo "    udp sport 68 udp dport 67 accept"
    echo "    udp sport 546 udp dport 547 accept"
  fi
  if [ -n "$dns4" ]; then
    echo "    ip daddr { ${dns4} } udp dport 53 accept"
    echo "    ip daddr { ${dns4} } tcp dport 53 accept"
  fi
  if [ -n "$dns6" ]; then
    echo "    ip6 daddr { ${dns6} } udp dport 53 accept"
    echo "    ip6 daddr { ${dns6} } tcp dport 53 accept"
  fi
  if [ "$NTP" -eq 1 ]; then
    echo "    udp dport 123 accept"
  fi
  echo "  }"
  echo "}"
}

# Ersetzt die Tabelle in einem Schritt (nft lädt eine Datei ganz oder gar nicht).
regeldatei() {
  echo "table inet ${TABLE}"
  echo "delete table inet ${TABLE}"
  regeln
}

dienst() {
  cat <<EOF
[Unit]
Description=InselHort Netzsperre (nftables)
DefaultDependencies=no
Wants=network-pre.target
After=nftables.service
Before=network-pre.target shutdown.target
Conflicts=shutdown.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=${1} -f ${RULES_FILE}

[Install]
WantedBy=sysinit.target
EOF
}

braucht_root() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "Dieser Schritt braucht root (sudo)." >&2
    exit 1
  fi
}

warnung() {
  if [ "$NTP" -eq 0 ]; then
    echo "# WARNUNG: NTP ist gesperrt. Ohne Zeitabgleich driftet die Uhr der Box,"
    echo "# und 2FA-Codes (zeitbasiert) schlagen irgendwann fehl. Bei Bedarf --allow-ntp."
  fi
}

case "$MODE" in
  --dry-run)
    echo "# Trockenlauf, es wird nichts verändert. Geplante Regeln:"
    regeln
    if [ "$PERSIST" -eq 1 ]; then
      echo "# Dauerhaft: ${RULES_FILE}"
      regeldatei
      echo "# Dauerhaft: ${UNIT_FILE}"
      dienst "$(command -v nft || echo /usr/sbin/nft)"
    else
      echo "# HINWEIS: Ohne --persist gelten die Regeln nur bis zum Neustart."
    fi
    warnung
    ;;
  --apply)
    braucht_root
    command -v nft >/dev/null || { echo "nft nicht gefunden." >&2; exit 1; }
    warnung
    regeldatei | nft -f -
    if [ "$PERSIST" -eq 1 ]; then
      install -d -m 755 "$(dirname "$RULES_FILE")"
      regeldatei > "$RULES_FILE"
      dienst "$(command -v nft)" > "$UNIT_FILE"
      systemctl daemon-reload
      systemctl enable "$UNIT"
    else
      echo "HINWEIS: Nach einem Neustart ist die Sperre weg. Dauerhaft: --apply --persist"
    fi
    echo "Netzsperre aktiv (Tabelle ${TABLE}). Entfernen: $0 --remove"
    ;;
  --remove)
    braucht_root
    if [ -e "$UNIT_FILE" ]; then
      systemctl disable "$UNIT" || true
      rm -f "$UNIT_FILE"
      systemctl daemon-reload
    fi
    rm -f "$RULES_FILE"
    nft delete table inet "${TABLE}" 2>/dev/null || true
    echo "Netzsperre entfernt."
    ;;
esac
