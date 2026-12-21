#!/usr/bin/env bash
# InselHort: harte Netzsperre auf Betriebssystem-Ebene (nftables).
# Blockiert ausgehenden Verkehr, außer Loopback, bestehende Verbindungen und
# den lokalen Ollama-Port. Standard ist --dry-run (zeigt nur den Regelsatz).
#
#   egress-nft.sh --dry-run   Regeln anzeigen (Standard)
#   egress-nft.sh --apply     Regeln setzen (braucht root)
#   egress-nft.sh --remove    Regeln entfernen (braucht root)
set -euo pipefail

TABLE="inselhort_egress"
OLLAMA_PORT="${OLLAMA_PORT:-11434}"
MODE="${1:---dry-run}"

regeln() {
  cat <<RULES
table inet ${TABLE} {
  chain output {
    type filter hook output priority 0; policy drop;
    oifname "lo" accept
    ct state established,related accept
    # Lokales Ollama (nur Loopback-Ziel, falls es nicht über lo läuft)
    ip daddr 127.0.0.0/8 tcp dport ${OLLAMA_PORT} accept
    ip6 daddr ::1 tcp dport ${OLLAMA_PORT} accept
  }
}
RULES
}

braucht_root() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "Dieser Schritt braucht root (sudo)." >&2
    exit 1
  fi
}

case "$MODE" in
  --dry-run)
    echo "# Trockenlauf, es wird nichts verändert. Geplante Regeln:"
    regeln
    ;;
  --apply)
    braucht_root
    command -v nft >/dev/null || { echo "nft nicht gefunden." >&2; exit 1; }
    nft delete table inet "${TABLE}" 2>/dev/null || true
    regeln | nft -f -
    echo "Netzsperre aktiv (Tabelle ${TABLE}). Entfernen: $0 --remove"
    ;;
  --remove)
    braucht_root
    nft delete table inet "${TABLE}" 2>/dev/null || true
    echo "Netzsperre entfernt."
    ;;
  *)
    echo "Aufruf: $0 [--dry-run|--apply|--remove]" >&2
    exit 2
    ;;
esac
