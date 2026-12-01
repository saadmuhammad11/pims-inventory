#!/usr/bin/env bash
# Closes the vision (8011) and OCR (8012) model servers to the network while
# leaving them open to this machine and its docker containers - which is all
# that uses them (journal of both services, 2026-11-16..23: 127.0.0.1 and
# 172.24/172.25 only). They have no API key, so anyone on the hospital Wi-Fi
# or the tailnet could otherwise use or flood the GPU PIMS depends on.
#
# The servers are started by other projects' scripts (Pension-AG,
# serve-paddleocr-vl.sh); this changes nothing about them, only the firewall.
# 8092 (speech) is NOT touched: other machines use it.
#
#   sudo bash docs/ops/model-ports-firewall.sh          # apply
#   sudo bash docs/ops/model-ports-firewall.sh undo     # remove the rules again
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 2; }
command -v ufw >/dev/null || { echo "ufw is not installed" >&2; exit 1; }

PORTS=(8011 8012)
# The network-facing interfaces: hospital Wi-Fi/LAN and Tailscale. Docker
# bridges, loopback and the 192.168.100/101 links to the model store are left alone.
IFACES=(wlP9s9 tailscale0)

echo "== before"; ufw status numbered | sed -n '1,60p'
for iface in "${IFACES[@]}"; do
  for port in "${PORTS[@]}"; do
    if [ "${1:-}" = undo ]; then
      ufw delete deny in on "$iface" to any port "$port" proto tcp || true
    else
      # Inserted first, so an earlier "allow" for the port cannot win.
      ufw insert 1 deny in on "$iface" to any port "$port" proto tcp
    fi
  done
done
echo "== after"; ufw status numbered | sed -n '1,60p'

echo "== PIMS can still reach them (from its backend container):"
cd "$(dirname "$0")/../.."
for port in "${PORTS[@]}"; do
  docker compose -f docker-compose.prod.yml exec -T backend python -c \
    "import httpx; print($port, httpx.get('http://host.docker.internal:$port/v1/models', timeout=5).status_code)" \
    || echo "$port: NOT reachable from PIMS - run with 'undo' and report this"
done
