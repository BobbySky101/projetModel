# Home AI Platform

A Python application that uses language models running on a home Ubuntu server through [Ollama](https://ollama.com). Its first planned application is **Smart Meal Planner**, which will build weekly dinner plans from recipes, pantry inventory and Quebec grocery prices.

> **Status: early development.** The server is operational and the Python layer can list its models. Text generation and recipe features are not working yet; see [Known issues](#known-issues).

## How it works

```text
Workstation                                  ai-server (Ubuntu)
application -> ModelRouter -> OllamaClient --HTTP :11434--> Ollama
```

| Component | Location | State |
|---|---|---|
| Ollama client | [`ollama_client.py`](src/projet_model/clients/ollama_client.py) | Lists models; generation fails |
| Model router | [`router.py`](src/projet_model/routing/router.py) | Passes mocked tests; fails with real Ollama responses |
| Recipe service (Spoonacular) | [`recipe_service.py`](src/modules/recipe_manager/recipe_service.py) | Draft |
| Config, logger, exceptions | [`src/projet_model/`](src/projet_model/) | Empty placeholders |

## Getting started

You need Python 3.10 or later, and access to an Ollama server. Commands are for Windows PowerShell, run from the repository root.

### 1. Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install requests python-dotenv pytest
```

This covers the client, router, recipe service and tests. `requirements.txt` and `pip install -e .` do not currently work (see [Known issues](#known-issues)).

### 2. Configure

```powershell
Copy-Item .env.example .env
```

Edit `.env`, which is ignored by Git:

| Variable | Purpose | Used by code? |
|---|---|---|
| `OLLAMA_HOST` | Ollama URL (default `http://127.0.0.1:11434`) | Yes |
| `DEFAULT_MODEL` | Preferred model (default `qwen3.5`) | Yes |
| `OAPI_TIMEOUT` | Request timeout in seconds (default `60`) | Yes |
| `OAPI_RETRIES` | Retry count | Read, but retries are not implemented |
| `RECIPE_API_KEY` | [Spoonacular](https://spoonacular.com/food-api/) key | Required to import `modules.recipe_manager` |
| `LOG_LEVEL`, `LOG_FILE`, `APP_NAME`, `DEBUG_MODE` | Reserved | No |

### 3. Connect to Ollama

The server firewall accepts Ollama connections from the trusted workstation only. There are two ways to connect:

- **Directly:** set `OLLAMA_HOST` to the server's address, as in `.env.example`.
- **Through SSH:** set `OLLAMA_HOST=http://127.0.0.1:11434` and keep this running in a separate terminal (`Ctrl+C` stops it):

  ```powershell
  ssh -N -L 11434:127.0.0.1:11434 ai-server
  ```

  The `ai-server` alias is described in [docs/services.md](docs/services.md).

Check the connection, using your own `OLLAMA_HOST` value:

```powershell
Invoke-RestMethod http://127.0.0.1:11434/api/tags
```

### 4. List models

```powershell
$env:PYTHONPATH = "src"
python -c "from projet_model.clients.ollama_client import get_client; print(get_client().list_models())"
```

An empty list means that there are no models or that the request failed; check the log output.

## Meal-planner tools

Standalone scripts in [`tools/`](tools/), run from the repository root with the venv's Python. They are not part of the `src/` package.

| Tool | What it does | Docs |
|---|---|---|
| [`import_recipe.py`](tools/mealie-agent/import_recipe.py) | Imports recipe URLs into Mealie: Mealie's normal import, plain-code ingredient parsing, and the local model only for doubtful lines. Needs the Mealie tunnel and `MEALIE_TOKEN` in `.env` | [import agent](docs/meal-planner/import-agent.md) |
| [`flyer.py`](tools/flyer/flyer.py) | Checks and shows hand-typed weekly Metro flyer deals (`new`, `check`, `show`) | |
| [`metro_prices.py`](tools/flyer/metro_prices.py) | `collect` reads the first pages of Metro's flyer listing and searches metro.ca for the terms in [`ingredients.txt`](tools/flyer/ingredients.txt), in your own Chrome, and writes a dated CSV of prices (regular, sale, member, unit). Needs the small extension in [`tools/flyer/chrome-extension/`](tools/flyer/chrome-extension/), loaded once, and `beautifulsoup4` | [Metro prices](docs/meal-planner/metro-prices.md) |

```powershell
python -m pip install beautifulsoup4
python tools/flyer/metro_prices.py collect --max-terms 3
```

`collect` options:

| Option | Default | Effect |
|---|---|---|
| `--flyer-pages N` | `5` | Reads the first N pages of Metro's flyer listing (about 54 items each, 37 pages in all) before the searches. Their rows have `term = circulaire` and the page number in `page`. `0` skips the flyer |
| `--max-terms N` | `60` | Searches at most N ingredient terms |
| `--limit N` | `10` | Keeps the first N results per search (flyer pages keep every item) |
| `--mealie` | off | Adds Mealie's food names to the terms (needs the tunnel and `MEALIE_TOKEN`) |
| `--dry-run` | off | Lists the pages it would open, without opening Chrome |

```powershell
python tools/flyer/metro_prices.py collect --flyer-pages 2    # 2 flyer pages, then the searches
python tools/flyer/metro_prices.py collect --flyer-pages 0    # searches only
python tools/flyer/metro_prices.py collect --flyer-pages 37 --max-terms 0   # the whole flyer, no searches
```

Metro blocks plain scripts and automated browsers (HTTP 403), so `metro_prices.py` loads pages in your normal Chrome. Start runs yourself and keep them small: Metro's terms on automated reading are unclear. Output goes to `tools/flyer/data/`, which is git-ignored.

## Tests

Until `pyproject.toml` is fixed, bypass it:

```powershell
$env:PYTHONPATH = "src"
python -m pytest -c NUL --rootdir . --import-mode=importlib tests/test_router.py
```

- `test_router.py` uses mocks and needs no server.
- `test_ollama_client.py` contacts `OLLAMA_HOST`, and can be slow when it is unreachable. Its generation test has no assertions.
- `test_recipe_service.py` is not collected by pytest, because its test class defines `__init__`.

The tools have their own offline tests:

```powershell
python -m pytest -c NUL --rootdir . tools/mealie-agent/test_parse.py tools/flyer/test_flyer.py tools/flyer/test_metro_prices.py
```

## Known issues

| Area | Problem |
|---|---|
| `pyproject.toml` | `[tool dotenv]` is invalid TOML, which breaks pytest and editable installs |
| `OllamaClient.generate()` | Passes `json=` to a helper that expects `json_data=`, so it returns `None`. Streaming is not implemented |
| `ModelRouter.select_model()` | Expects model names, but `list_models()` returns dictionaries, so selection fails |
| `RecipeService` | `create_recipe_object()` and `import_from_url()` return `None` |
| `modules.recipe_manager` | Raises an error on import if `RECIPE_API_KEY` is unset |

## Troubleshooting

- **Connection refused or timeout:** check that the tunnel is running, or that your machine is allowed by the [firewall](docs/security.md). On the server, run `systemctl status ollama`.
- **Port 11434 already in use:** a local Ollama may be running. Use `-L 11435:127.0.0.1:11434` and set `OLLAMA_HOST=http://127.0.0.1:11435`.
- **`No module named 'projet_model'`:** set `PYTHONPATH` to `src` in the current terminal.

## Documentation

- **Plan:** [roadmap](ROADMAP/ROADMAP.md), [current state](docs/current-state.md)
- **Server:** [installation](docs/local-ai/phase1-installation.md), [configuration](docs/local-ai/phase2-configuration.md), [hardware](docs/hardware.md), [storage](docs/storage.md), [network](docs/network.md), [security](docs/security.md), [services](docs/services.md), [incidents](docs/incidents.md)
- **Application platform:** [phase 3 design](docs/local-ai/phase3-application-platform.md)
- **Meal planner:** [vision](docs/meal-planner/phase_1_project_vision.md), [requirements](docs/meal-planner/phase_2_functional_requirements.md), [data](docs/meal-planner/phase_3_data_architecture.md), [architecture](docs/meal-planner/phase_4_technical_architecture.md), [grocery collection](docs/meal-planner/phase4-grocery-collection.md), [implementation](docs/meal-planner/phase_5_implementation_roadmap.md), [MVP](docs/meal-planner/phase_6_mvp_and_success_criteria.md), [Mealie findings](docs/meal-planner/mealie-findings.md), [recipe import](docs/meal-planner/import-agent.md), [Metro prices](docs/meal-planner/metro-prices.md)
