# AI Server and Mealie Setup

**Status:** working as of 2026-11-30. Secrets are not recorded here.

## Access

- **Host:** `ai-server` (Ubuntu Server 26.04 LTS, per `docs/current-state.md`).
- **SSH:** key-based login with an Ed25519 key (see `docs/security.md`). The `ai-server` alias is in `~/.ssh/config` on the workstation.
- **Tunnel for Ollama** (run in a separate PowerShell window):
  ```powershell
  ssh -N -L 11434:127.0.0.1:11434 ai-server
  ```
- **Tunnel for Mealie** (same idea, different port):
  ```powershell
  ssh -N -L 9000:127.0.0.1:9000 ai-server
  ```
- **Firewall (nftables):** only SSH (22) and Ollama (11434) are open, and only from the workstation at 192.168.0.87. Port 9000 is not open to the LAN, so Mealie is reached only through the tunnel.

## Assistant access (restricted key)

An AI assistant working in this project can run a fixed list of server commands, without a password and without a full shell. It uses its own key, which the server accepts only for one wrapper script.

- **Workstation:** key pair `~/.ssh/ai_assistant_ed25519` (no passphrase, so it runs non-interactively). SSH alias `ai-helper` in `~/.ssh/config`, pointing to the same host as `ai-server` with `IdentitiesOnly yes`.
- **Server:** `~/ai-helper/run.sh` maps command names to actions. The key's entry in `~/.ssh/authorized_keys` starts with `restrict,command="/home/maddodvapeur/ai-helper/run.sh"`, which turns off port forwarding, a terminal and agent forwarding, so the key can only run the wrapper.
- **Allowed commands:** `mealie-status`, `mealie-logs`, `ollama-log`, `ollama-models`, `gpu`, `proxy-start`, `proxy-stop`, `traffic-tail`, `replay`. Anything else is refused with `not allowed`.
- **Use:** `ssh ai-helper <command>`, for example `ssh ai-helper mealie-status`.
- **Adding a command:** add a line to the `case` block in `run.sh`. Keep state-changing actions (restarts, deletions, firewall changes) in a separate wrapper and key, and confirm them with the user first.

**Setup pitfalls we hit:**
1. An `authorized_keys` line without the key type (`ssh-ed25519`) is silently ignored. The server then asks for a password. Check with `ssh-keygen -lf ~/.ssh/authorized_keys`, which should list every key.
2. Verify with `ssh -v` on the workstation, which shows the key offered and the server's refusal.
3. Reloading SSH is not needed for `authorized_keys` changes, since the file is read on every login.

## Hardware

- GPU: NVIDIA GeForce GTX 1070, 8 GB VRAM.
- Driver 580.178.04, CUDA 13.0.

## Ollama

- Runs as the `ollama` systemd service. Models are stored in `/mnt/ai-ssd/ollama`.
- Context length is set with a systemd override:
  ```bash
  sudo systemctl edit ollama
  # [Service]
  # Environment="OLLAMA_CONTEXT_LENGTH=16384"
  sudo systemctl restart ollama
  ```
  The default is 4096, which was too small for full recipe pages. 16384 was used in the latest tests and fits on the GPU (about 4 GB used with `llama3.2`).
- Models installed (from `/api/tags`, 2026-11-29):
  | Model | Capabilities | Notes |
  |---|---|---|
  | `qwen3.5:4b` | completion, tools, thinking, vision | Thinking mode must be turned off for structured output (see experiments log) |
  | `llama3.2:latest` | completion, tools | No thinking mode; less accurate on French units |
  | `qwen2.5-coder:1.5b-base` | completion | Not used |
  | `nomic-embed-text:latest` | embedding | Not a chat model |

## Docker

- Installed from Docker's official apt repository (`docker-ce`, `docker-compose-plugin`).
- Data root moved to `/mnt/ai-ssd/docker` (`/etc/docker/daemon.json`).
- The user `maddodvapeur` is in the `docker` group. That group is effectively root, so keep it limited.

## Mealie

- **Compose file:** `~/mealie/compose.yaml` on the server.
- **Image:** `ghcr.io/mealie-recipes/mealie:v3.31.0` (latest release at the time of setup).
- **Networking:** `network_mode: host`, so the container can reach Ollama on `127.0.0.1:11434`. Mealie listens on port 9000 on all interfaces, and the firewall keeps it private.
- **Data:** `/mnt/ai-ssd/mealie`, owned by uid/gid 1000.
- **Settings in compose:** `TZ=America/Montreal`, `BASE_URL=http://localhost:9000`, `ALLOW_SIGNUP=false` (signup was enabled only to create the admin account).
- **Start, stop, logs:**
  ```bash
  cd ~/mealie
  docker compose up -d
  docker compose logs --tail=100 mealie
  docker compose down
  ```
- **Upgrade:** change the tag in `compose.yaml`, then `docker compose pull && docker compose up -d`. Back up first.
- **Backup** (stop the container first):
  ```bash
  docker compose down
  sudo tar -czf /mnt/backup/mealie-$(date +%F).tar.gz -C /mnt/ai-ssd mealie
  docker compose up -d
  ```
- **AI provider:** the Ollama provider was configured during testing, then removed from the group settings. Mealie is currently using its non-AI ingredient parser (see `mealie-findings.md`).

## Debugging proxy

Mealie's logs show errors but not the requests it sends. To see the full prompts and responses, the scripts that were in `tools/ai-proxy/` act as a logging proxy. They were removed from the repo on 2026-12-01, when Mealie's AI import was dropped; the last version is in commit `3186bba` (`git show 3186bba:tools/ai-proxy/proxy.py`):

- `proxy.py` listens on `127.0.0.1:11435`, logs each request and response to `~/ai-proxy/traffic.jsonl`, and forwards to Ollama. For Qwen models it adds `reasoning_effort: "none"` to chat requests.
- `replay.py` replays the last chat request with three variants (as-is, reasoning off, llama3.2) and saves the outputs to `~/ai-proxy/out-*.json`.

To use it: copy the scripts to `~/ai-proxy/` on the server, run `nohup python3 ~/ai-proxy/proxy.py > ~/ai-proxy/proxy.out 2>&1 &`, and set Mealie's AI provider base URL to `http://127.0.0.1:11435/v1`. Stop it with `pkill -f ~/ai-proxy/proxy.py`, and delete `traffic.jsonl` afterwards, because it contains recipe text.

## Open items

- The Spoonacular key found in `.env.example` (see the repo's `.env.example`) may be a real key. Confirm whether it is real, rotate it if so, and replace it with a placeholder.
