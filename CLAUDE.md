# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this project is

**Smart Meal Planner**: collects grocery prices online (Metro for now), and uses the recipes in [Mealie](https://mealie.io) to plan weekly dinners that balance cost and variety. Local language models run on a home Ubuntu server (`ai-server`) through [Ollama](https://ollama.com).

Two pieces work: recipe import into Mealie and Metro price collection. The planner is being built: `tools/planner/link.py terms` writes Metro search terms for the Foods still to link, and `link.py link` asks the user to approve Metro Products for each one (saved in Mealie food extras). `costs.py` prices every recipe, and `plan.py` chooses the week's Dinners and writes them to Mealie. Its scope and decisions are in `docs/meal-planner/mvp.md`, which overrides any older plan.

The workstation runs Windows and PowerShell. The server runs Ubuntu 26.04 with Mealie (Docker, port 9000, reached only through an SSH tunnel) and Ollama (`:11434`).

## Repository layout

| Path | What it is |
|---|---|
| `tools/mealie-agent/` | Recipe import into Mealie: `import_recipe.py` (the command), `regex_parse.py` (plain-code parser), `direct.py` (local model call for doubtful lines, and fixture helpers), `writeback.py` (`apply()`: match foods, save), `mealie_api.py` (client; CLI `get`, `delete`). `fixtures/`, `score.py` and `test_parse.py` for testing. `runs/` is git-ignored and holds `created.json`, `created_foods.json` and recipe backups. See `docs/meal-planner/import-agent.md`. |
| `tools/flyer/` | `metro_prices.py collect` opens Metro flyer pages and searches for the terms in `ingredients.txt` in the user's own Chrome; the extension in `chrome-extension/` sends the product tiles back to the script on 127.0.0.1. Writes `data/metro-prices-DATE.csv` (git-ignored). See `docs/meal-planner/metro-prices.md`. |
| `tools/planner/` | The planner. `link.py terms`: reads the recipe library from Mealie and writes search-term files (≤ 60 terms each) to `tools/flyer/data/` for the non-Staple Foods with no Metro link. `link.py link`: interactive; shows this week's candidates per Food and saves the approved product codes in Mealie. `costs.py`: read-only report of every recipe's Used cost for 4 portions (`--detail SLUG` for one recipe's lines). `plan.py`: chooses the week's Dinners (rules in its docstring), lets the user swap, and on `y` writes the Mealie meal plan and shopping list; `--dry-run` writes nothing. Settings in `tools/planner/settings.json` (git-ignored). `test_link.py`, `test_costs.py`, `test_plan.py` for testing. |
| `docs/meal-planner/` | `mvp.md` (scope, decisions), `import-agent.md`, `metro-prices.md`, `mealie-findings.md`, `ai-server-setup.md`. |
| `docs/` | Server docs (hardware, network, security, storage, services, incidents, `local-ai/` install and configuration). `docs/current-state.md` is the status snapshot. |

There is no Python package: each tool is a standalone script, run from the repo root with the venv's Python. `metro_prices.py --mealie` imports `mealie_api` from `tools/mealie-agent/`.

## Setup and commands

Use Windows PowerShell from the repo root. Python 3.10 or later.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Offline tests (verified 2026-12-14: 65 passed):

```powershell
python -m pytest -c NUL --rootdir . tools/mealie-agent/test_parse.py tools/flyer/test_metro_prices.py tools/planner/test_link.py tools/planner/test_costs.py tools/planner/test_plan.py
```

`-c NUL` stops pytest from looking for a config file; there is none.

## Configuration

`.env` (git-ignored) holds `MEALIE_URL` (default `http://127.0.0.1:9000`) and `MEALIE_TOKEN`. `.env.example` is the template. `mealie_api.load_env()` reads only those two keys. The Ollama address is hard-coded in `direct.py` (`OLLAMA`), with the model settings in `direct.BASE`.

## Working rules

- **Mealie facts:** read `docs/meal-planner/mealie-findings.md` before stating one. Label each claim as verified, documented or unverified.
- **Metro:** never add bot-detection evasion (stealth flags, faked fingerprints). If Metro blocks the Chrome-and-extension route, stop and report. Keep runs small and started by the user.
- **Server:** do not assume Ollama or the Mealie tunnel is reachable. Mark live results as "not run" when they are not.
- **Removed history:** the Ollama client and router package (`src/`), the Spoonacular service, the hand-typed flyer trial, the PDF vision test, the Mealie AI tuning code and the old phase design docs were removed on 2026-12-14. Their last version is in commit `5b991b3`. Earlier removals are listed in `import-agent.md`.

## Conventions

- **Language:** code, comments and docs are in English. Recipe sources and some Mealie examples are in French.
- **Docs and status:** update `docs/current-state.md` and the README when behaviour changes. Keep the README's install commands true.
- **Secrets:** never commit `.env`, tokens or keys. `.gitignore` covers `.env`, `*.pem` and `.secrets/`.
- **Local only:** `.iso/` and `.venv/` are git-ignored. Do not read or search `.iso/`.
- **Branch:** `main` is the default branch.
