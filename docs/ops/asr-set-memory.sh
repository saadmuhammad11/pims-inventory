#!/usr/bin/env bash
# Sets --gpu-memory-utilization of the Qwen3-ASR service (port 8092) and
# restarts it. Changes nothing else. See asr-before-restart.md.
#   sudo bash docs/ops/asr-set-memory.sh 0.05
set -euo pipefail

VALUE="${1:?usage: sudo bash asr-set-memory.sh <fraction, e.g. 0.05>}"
UNIT=/etc/systemd/system/qwen3-asr.service
KEEP="$UNIT.before-2026-11-23"

[[ "$VALUE" =~ ^0\.[0-9]{1,3}$ ]] || { echo "not a fraction like 0.05: $VALUE" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 2; }
grep -q -- '--gpu-memory-utilization [0-9.]\+' "$UNIT" || { echo "flag not found in $UNIT" >&2; exit 1; }

# Never interrupt a transcription: wait (up to 10 minutes) until nothing runs.
for attempt in $(seq 1 120); do
  busy=$(curl -s -m 5 http://127.0.0.1:8092/metrics \
    | awk '/^vllm:num_requests_(running|waiting)\{/ {sum += $NF} END {print sum + 0}') || busy=0
  [ "${busy%.*}" = 0 ] && break
  [ "$attempt" = 120 ] && { echo "still busy after 10 minutes - nothing changed" >&2; exit 1; }
  echo "busy ($busy requests) - waiting"; sleep 5
done

[ -e "$KEEP" ] || cp -p "$UNIT" "$KEEP"
sed -i -E "s/(--gpu-memory-utilization )[0-9.]+/\1$VALUE/" "$UNIT"
echo "changed:"; diff "$KEEP" "$UNIT" || true
systemctl daemon-reload
systemctl restart qwen3-asr.service
echo "restarted with --gpu-memory-utilization $VALUE; the model takes a minute or two to load."
echo "now run:  bash docs/ops/asr-verify.sh"
