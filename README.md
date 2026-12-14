# Smart Meal Planner

Plans weekly dinners from the recipes in [Mealie](https://mealie.io), choosing them for cost and variety from current Quebec grocery prices. Language models run locally on a home Ubuntu server (`ai-server`) through [Ollama](https://ollama.com).

> **Status: early development.** Two pieces work: importing recipes into Mealie, and collecting Metro prices. The planner itself (choosing recipes by cost and variety) is not built yet. The plan is in [docs/meal-planner/mvp.md](docs/meal-planner/mvp.md).

## How it fits together

```text
Workstation (Windows)                                ai-server (Ubuntu)
tools/mealie-agent/import_recipe.py --tunnel :9000--> Mealie (recipes, foods)
                                    --HTTP :11434---> Ollama (qwen3.5:4b, doubtful ingredient lines only)
tools/flyer/metro_prices.py -> your Chrome + extension -> metro.ca -> dated CSV of prices
```

| Piece | Location | State |
|---|---|---|
| Recipe import into Mealie | [`tools/mealie-agent/`](tools/mealie-agent/) | Working (2026-12-01) |
| Metro price collection | [`tools/flyer/`](tools/flyer/) | Working; first live run 2026-12-07, prices not yet checked by hand |
| Planner (cost and variety) | not started | Planned, see [MVP](docs/meal-planner/mvp.md) |

## Getting started

You need Python 3.10 or later. Commands are for Windows PowerShell, run from the repository root.

### 1. Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. Configure

```powershell
Copy-Item .env.example .env
```

Edit `.env`, which is ignored by Git:

| Variable | Purpose |
|---|---|
| `MEALIE_URL` | Mealie address, default `http://127.0.0.1:9000` (through the tunnel) |
| `MEALIE_TOKEN` | Mealie API token. Never commit it |

The Ollama address is set in [`direct.py`](tools/mealie-agent/direct.py) (`OLLAMA`), not in `.env`.

### 3. Open the Mealie tunnel

Mealie is reachable only through SSH. Keep this running in a separate terminal (`Ctrl+C` stops it):

```powershell
ssh -N -L 9000:127.0.0.1:9000 ai-server
```

The `ai-server` alias is described in [docs/services.md](docs/services.md).

## Tools

Standalone scripts, run from the repository root with the venv's Python.

| Tool | What it does | Docs |
|---|---|---|
| [`import_recipe.py`](tools/mealie-agent/import_recipe.py) | Imports recipe URLs into Mealie: Mealie's normal import, plain-code ingredient parsing, and the local model only for doubtful lines. Needs the tunnel and `MEALIE_TOKEN` | [recipe import](docs/meal-planner/import-agent.md) |
| [`metro_prices.py`](tools/flyer/metro_prices.py) | `collect` reads the first pages of Metro's flyer listing and searches metro.ca for the terms in [`ingredients.txt`](tools/flyer/ingredients.txt), in your own Chrome, and writes a dated CSV of prices (regular, sale, member, unit). Needs the extension in [`chrome-extension/`](tools/flyer/chrome-extension/), loaded once | [Metro prices](docs/meal-planner/metro-prices.md) |
| [`mealie_api.py`](tools/mealie-agent/mealie_api.py) | `get SLUG` prints a recipe; `delete SLUG` deletes a recipe, only if the import tool created it | |

```powershell
python tools/mealie-agent/import_recipe.py URL --dry-run      # parse and show, create nothing
python tools/mealie-agent/import_recipe.py --file urls.txt    # one URL per line, # for comments
python tools/flyer/metro_prices.py collect --max-terms 3      # small first run
```

`collect` options:

| Option | Default | Effect |
|---|---|---|
| `--flyer-pages N` | `5` | Reads the first N pages of Metro's flyer listing (about 54 items each, 37 pages in all) before the searches. Their rows have `term = circulaire` and the page number in `page`. `0` skips the flyer |
| `--max-terms N` | `60` | Searches at most N ingredient terms |
| `--limit N` | `10` | Keeps the first N results per search (flyer pages keep every item) |
| `--mealie` | off | Adds Mealie's food names to the terms (needs the tunnel and `MEALIE_TOKEN`) |
| `--dry-run` | off | Lists the pages it would open, without opening Chrome |

Metro blocks plain scripts and automated browsers (HTTP 403), so `metro_prices.py` loads pages in your normal Chrome. Start runs yourself and keep them small: Metro's terms on automated reading are unclear. Output goes to `tools/flyer/data/`, which is git-ignored.

## Tests

Offline, no server needed:

```powershell
python -m pytest -c NUL --rootdir . tools/mealie-agent/test_parse.py tools/flyer/test_metro_prices.py tools/planner/test_link.py tools/planner/test_costs.py tools/planner/test_plan.py
```

## Troubleshooting

- **`MEALIE_TOKEN is not set`:** add it to `.env` (see step 2).
- **Connection refused on port 9000:** the Mealie tunnel is not running (see step 3).
- **Model calls time out:** check Ollama on the server with `systemctl status ollama`, and that your machine is allowed by the [firewall](docs/security.md).

## Documentation

- **Meal planner:** [MVP and decisions](docs/meal-planner/mvp.md), [recipe import](docs/meal-planner/import-agent.md), [Metro prices](docs/meal-planner/metro-prices.md), [Mealie findings](docs/meal-planner/mealie-findings.md), [Mealie and Ollama on the server](docs/meal-planner/ai-server-setup.md)
- **Server:** [current state](docs/current-state.md), [installation](docs/local-ai/phase1-installation.md), [configuration](docs/local-ai/phase2-configuration.md), [hardware](docs/hardware.md), [storage](docs/storage.md), [network](docs/network.md), [security](docs/security.md), [services](docs/services.md), [incidents](docs/incidents.md)
