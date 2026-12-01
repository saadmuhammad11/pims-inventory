#!/usr/bin/env bash
# Checks the Qwen3-ASR service after a restart: healthy, answers a test
# transcription, and how much memory it holds. Needs no sudo.
set -uo pipefail
CLIP=/usr/share/sounds/alsa/Front_Center.wav

echo "waiting for :8092 (up to 10 minutes)..."
for attempt in $(seq 1 120); do
  [ "$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8092/health)" = 200 ] && break
  state=$(systemctl is-active qwen3-asr.service)
  [ "$attempt" = 120 ] && { echo "FAILED: not healthy after 10 minutes (service: $state)"; journalctl -u qwen3-asr.service --no-pager -n 25; exit 1; }
  sleep 5
done
echo "health: 200"
systemctl show qwen3-asr.service -p ActiveState -p NRestarts -p ExecMainStartTimestamp
echo "command: $(tr '\0' ' ' < /proc/$(systemctl show qwen3-asr.service -p MainPID --value)/cmdline)"

reply=$(curl -s -m 120 http://127.0.0.1:8092/v1/audio/transcriptions -F file=@"$CLIP" -F model=qwen3-asr)
echo "transcription: $reply"
echo "$reply" | grep -qi 'front' || { echo "FAILED: the test clip was not transcribed"; exit 1; }

echo "memory held by model servers (MiB):"
nvidia-smi --query-compute-apps=pid,used_memory,name --format=csv,noheader
free -m | sed -n 1,3p
echo "OK"
