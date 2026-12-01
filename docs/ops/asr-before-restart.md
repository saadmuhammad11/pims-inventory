# Qwen3-ASR server (port 8092): state before the memory change

Recorded 2026-11-23 11:05 PKT, before anything was changed. This server is
**not part of PIMS** (it serves the voice-bot projects); it shares the DGX
Spark's memory with the PIMS vision and OCR models. Everything needed to put
it back exactly as it was is on this page.

## How it runs

- A **system systemd service**: `qwen3-asr.service`, enabled (starts at boot),
  `Restart=always`. Not docker, not tmux/screen, not a script.
- Unit file: `/etc/systemd/system/qwen3-asr.service` (root-owned, no drop-ins),
  sha256 `f3478c97c47d3b386e99fc118c65a00e78a5697d3cd5dae4e7d270c90ca7e0b2`.
- Running since Wed 2026-11-18 10:06:27 PKT, main PID 37984, engine PID 43718.
- `ensure_running.sh` of the voice-bot project (run from the user crontab at
  `@reboot`) only *waits* for port 8092; it does not start this server.

## The unit file, exactly

```ini
[Unit]
Description=Qwen3-ASR (vLLM, OpenAI API) on :8092
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=tmc
Group=tmc
WorkingDirectory=/home/tmc
Environment=HF_HOME=/home/tmc/.cache/huggingface
Environment=HF_HUB_OFFLINE=1
Environment=PATH=/home/tmc/vllm_env/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/home/tmc/vllm_env/bin/vllm serve Qwen/Qwen3-ASR-0.6B \
  --served-model-name qwen3-asr --gpu-memory-utilization 0.2 \
  --enforce-eager --host 0.0.0.0 --port 8092
Restart=always
RestartSec=10
TimeoutStartSec=0
KillMode=mixed
LimitNOFILE=1048576

[Install]
WantedBy=multi-user.target
```

Full command line of the running process:

```
/home/tmc/vllm_env/bin/python3 /home/tmc/vllm_env/bin/vllm serve Qwen/Qwen3-ASR-0.6B --served-model-name qwen3-asr --gpu-memory-utilization 0.2 --enforce-eager --host 0.0.0.0 --port 8092
```

User `tmc`, group `tmc`, working directory `/home/tmc`. Environment set by the
unit: `HF_HOME=/home/tmc/.cache/huggingface`, `HF_HUB_OFFLINE=1`,
`PATH=/home/tmc/vllm_env/bin:/usr/local/bin:/usr/bin:/bin`.

## Measured before

| | |
|---|---|
| Memory held by the engine (nvidia-smi, PID 43718) | 23,187 MiB |
| Host memory | 124,610 MiB total, 116,140 used, 8,469 available |
| Swap | 15,426 of 16,383 MiB used |
| `/health` | 200 |
| `/v1/models` | `qwen3-asr`, `max_model_len` 65536 |
| Requests running / waiting (`/metrics`) | 0 / 0 |
| Last real request | `POST /v1/audio/transcriptions` at 09:54:42 from 10.170.0.240 |
| Test: `/usr/share/sounds/alsa/Front_Center.wav` | `{"text":"Front, center."}` in 0.86 s |

Clients seen polling it: 127.0.0.1 (every 5 s), 10.170.0.240, 10.170.1.132.

## The change

Only `--gpu-memory-utilization`: `0.2` -> `0.05` (fallback `0.08`). Nothing
else: same port, model, user, flags and environment.

```
sudo bash docs/ops/asr-set-memory.sh 0.05
bash docs/ops/asr-verify.sh
```

`asr-set-memory.sh` copies the unit file to
`/etc/systemd/system/qwen3-asr.service.before-2026-11-23` first (once), refuses
to act while a request is running, edits that one value, reloads systemd and
restarts the service.

## Putting it back exactly

```
sudo bash docs/ops/asr-set-memory.sh 0.2
```

or, by hand: `sudo cp /etc/systemd/system/qwen3-asr.service.before-2026-11-23
/etc/systemd/system/qwen3-asr.service && sudo systemctl daemon-reload && sudo
systemctl restart qwen3-asr.service`. The restored file must have the sha256
given above.
