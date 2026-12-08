# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this project is

**Home AI Platform**: a Python application that calls language models running on a home Ubuntu server (`ai-server`) through [Ollama](https://ollama.com). The first planned application is the **Smart Meal Planner**, which will build weekly dinner plans from recipes, pantry inventory and Quebec grocery prices.

The project is in early development. Only the Ollama client and the model router have working code, and the router's tests use mocks. Text generation does not work yet against the real server (see [Known issues](#known-issues)).

The workstation runs Windows and PowerShell. The AI server runs Ubuntu 26.04 with Ollama, reachable at `:11434` directly or through an SSH tunnel.

## Repository layout

| Path | What it is |
|---|---|
| `src/projet_model/clients/ollama_client.py` | `OllamaClient`: HTTP calls to Ollama (`/api/tags`, `/api/generate`). Singleton via `get_client()`. |
| `src/projet_model/routing/router.py` | `ModelRouter`: picks a model and delegates generation to the client. Singleton via `get_router()`. |
| `src/projet_model/{config,logger}/`, `exceptions.py` | Empty placeholders. Nothing imports them yet. |
| `src/modules/recipe_manager/recipe_service.py` | `RecipeService`: Spoonacular client and `Recipe` dataclass. Draft. |
| `src/modules/recipe_manager/__init__.py` | Loads `.env` on import, and needs `RECIPE_API_KEY` (see [Configuration](#configuration)). |
| `src/note` | Scratch list of API links (Spoonacular, epiceries.ca, Mealie demo). Not code. |
| `tests/` | `test_router.py` (mocks, offline), `test_ollama_client.py` (needs a live server), `test_recipe_service.py` (not collected by pytest). |
| `tools/mealie-agent/` | Recipe import into Mealie, run from the workstation: `import_recipe.py` (the command), `regex_parse.py`, `direct.py` (local model call), `writeback.py`, `mealie_api.py`. Fixtures and `test_parse.py` for testing. `runs/` is git-ignored. See `docs/meal-planner/import-agent.md`. |
| `tools/flyer/` | Standalone trial: hand-typed weekly Metro flyer deals (`flyer.py new`, `check`, `show`), and `metro_prices.py collect`, which opens metro.ca searches for the terms in `ingredients.txt` in the user's own Chrome; the extension in `chrome-extension/` sends the product tiles back to the script on 127.0.0.1. Runs on the workstation. Data is git-ignored. See `docs/meal-planner/metro-prices.md`. |
| `docs/` | Server, network, security and meal-planner documentation. `docs/current-state.md` is the status snapshot. |
| `docs/meal-planner/mealie-findings.md` | What was verified and documented about Mealie. Use it for claims about Mealie. |
| `ROADMAP/` | Phase plans (`PHASE1.md`, `PHASE2.md`, `ROADMAP.md`). |
| `.github/agents/LocalAssistant.agent.md` | A read-only persona for a local Ollama assistant. It is **not** an instruction for Claude. |

The `src/` directory is the import root. Imports look like `from projet_model.routing.router import ModelRouter`.

## Setup and commands

Use Windows PowerShell from the repo root. Python 3.10 or later is required, because the code uses `X | None` annotations.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install requests python-dotenv pytest
```

`requirements.txt` and `pip install -e .` do not work yet. `pyproject.toml` contains invalid TOML (`[tool dotenv]`, a space in the table name), which breaks pytest and editable installs. Until that is fixed, pass `-c NUL` to bypass it.

Run the offline tests (verified: 6 passed):

```powershell
$env:PYTHONPATH = "src"
python -m pytest -c NUL --rootdir . --import-mode=importlib tests/test_router.py
```

List the models on the server:

```powershell
$env:PYTHONPATH = "src"
python -c "from projet_model.clients.ollama_client import get_client; print(get_client().list_models())"
```

`test_ollama_client.py` contacts `OLLAMA_HOST` and can be slow when the server is unreachable. Its generation test has no assertions.

## Configuration

Settings come from environment variables, read from `.env` (git-ignored). `.env.example` is the template. Copy it with `Copy-Item .env.example .env`.

| Variable | Default in code | Used by |
|---|---|---|
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | `OllamaClient` |
| `OAPI_TIMEOUT` | `60` | `OllamaClient` (seconds) |
| `OAPI_RETRIES` | `2` | Read, but **retries are not implemented** |
| `DEFAULT_MODEL` | `qwen3.5` | `ModelRouter.select_model()` |
| `RECIPE_API_KEY` | none | `modules.recipe_manager` (required on import) |
| `LOG_LEVEL`, `LOG_FILE`, `APP_NAME`, `DEBUG_MODE` | none | Reserved, not read |

`.env.example` uses different values from the code defaults (for example `OAPI_TIMEOUT=30`, `DEFAULT_MODEL=qwen3.5:4B`). Treat `.env` as the source of truth on a given machine.

`load_dotenv()` runs at import time in `ollama_client.py` and in `modules/recipe_manager/__init__.py`. The `recipe_manager` module then does `os.environ["RECIPE_API_KEY"] = os.environ.get(...)`, which raises a `TypeError` when the key is unset, because `os.environ` values must be strings.

## Architecture

```text
Workstation                                  ai-server (Ubuntu)
application -> ModelRouter -> OllamaClient --HTTP :11434--> Ollama
```

- **`OllamaClient`** wraps `requests`. Public methods: `list_models()`, `generate(model, prompt)`, `is_available()`. Every method catches exceptions and returns an empty list, `None` or `False`. Errors surface only in the log, not to the caller.
- **`ModelRouter`** calls `get_available_models()` and `select_model(prompt, priority_models)`. Selection order: the priority list, then `DEFAULT_MODEL`, then the first model without "system" in its name. `generate()` raises `ValueError` if no model is found or the client returns `None`.
- Both modules use singletons (`get_client`, `get_router`), so tests must reset `_instance` or patch `_get_client` (see `tests/test_router.py`).
- Logger names: `OllamaClient`, `ModelRouter`, and `__name__` in `recipe_service`.

### Recipe service

`RecipeService(api_key)` targets `https://api.spoonacular.com/recipes`. It sends the key in an `X-App-ID` header. `search_recipes()` and `get_recipe_by_id()` are roughly usable. `import_from_url()` is a stub that always returns `None`. `create_recipe_object()` depends on the Spoonacular response shape and returns `None` on failure. Treat the module as a draft.

## Known issues

These come from reading the code. Verify them before fixing.

| Area | Problem |
|---|---|
| `pyproject.toml` | Invalid `[tool dotenv]` table breaks pytest and `pip install -e .` |
| `OllamaClient.generate()` | Calls `self._make_request("POST", url, json=payload)`, but the helper's parameter is `json_data`. The `TypeError` is caught and `generate()` returns `None`. Streaming is not implemented. |
| `OllamaClient._make_request_inner()` | Sends `json={}` on GET requests too |
| `ModelRouter.select_model()` | Compares names with `m in models`, but `list_models()` returns dicts from `/api/tags`, so selection fails |
| `ModelRouter.generate()` | Returns `str(result)` of a dict, not the generated text |
| `RecipeService` | `import_from_url()` always returns `None`; `create_recipe_object()` returns `None` on empty or unexpected data |
| `modules.recipe_manager` | Import raises `TypeError` when `RECIPE_API_KEY` is unset |
| `tests/test_recipe_service.py` | Its class defines `__init__`, so pytest does not collect it. Its methods return booleans instead of asserting. |

## Mealie and Ollama investigation

The meal planner uses [Mealie](https://mealie.io) as its recipe front end. Mealie's own "Import with AI" was tested and dropped (2026-12-01). Recipes are imported with `tools/mealie-agent/import_recipe.py URL [--dry-run]`: Mealie's normal URL import, then each ingredient line parsed by plain code, with only doubtful lines sent to `qwen3.5:4b` on Ollama, then the result saved through Mealie's API. It needs the Mealie tunnel and `MEALIE_TOKEN` in `.env`. Results and decisions are in `docs/meal-planner/import-agent.md`.

- Offline test: `python -m pytest -c NUL --rootdir . tools/mealie-agent/test_parse.py`.
- The logging proxy and `parse_eval.py` used for the Mealie AI tests were removed from the repo (last version in commit `3186bba`). A copy may still be on the server in `~/ai-proxy/`.
- Documentation and verification are kept apart. Read `docs/meal-planner/mealie-findings.md` before stating a Mealie fact. Label each claim as verified, documented or unverified.

## Conventions

- **Language:** code, comments and most docs are in English. Recipe sources and some Mealie examples are in French.
- **Docs and status:** update `docs/current-state.md` and the README's "Known issues" table when behaviour changes. Keep the README's install commands true.
- **Secrets:** never commit `.env`, keys, or the contents of `traffic.jsonl`. The `.gitignore` already covers `.env`, `*.pem` and `.secrets/`.
- **Large and binary files:** `.iso/`, `dist/`, `.venv/` and `logs/` are git-ignored or local only. Do not read or search `.iso/`.
- **Branch:** `main` is the default branch.
- **Scope:** `.github/agents/LocalAssistant.agent.md` describes a separate read-only assistant. Do not apply its rules to Claude Code work in this repo.

## Notes for Claude

- Before changing the Ollama client or router, read `tests/test_router.py` to see the mock pattern. Run it offline. `test_ollama_client.py` needs a live server, so mark results as "not run" if the server is unreachable.
- The README's "Known issues" list and this file should agree. If you fix one of the issues above, update both.
- Do not assume the server is reachable. Check `OLLAMA_HOST` in `.env` first.
- `tools/mealie-agent/` is not part of the package under `src/`. Run its scripts from the repo root with the venv's Python.
