# Recipe import agent

How Claude tests and improves Mealie's "Import with AI" on the local models. Read this first to resume the work.

## Goal

A correct import of Ricardo recipes through Mealie's own API, starting with
https://www.ricardocuisine.com/recettes/9764-chili-a-la-viande-chili-con-carne-le-meilleur

Loop: read the current model, read the current prompts, import by URL with AI, read the saved recipe, read the logs, change **one** thing, repeat. Every result comes from the real Mealie. No simulation counts.

## Access

| What | How |
|---|---|
| Mealie API | The user opens the tunnel: `ssh -N -L 9000:127.0.0.1:9000 ai-server` |
| Token | `MEALIE_TOKEN` in `.env` (never printed, never committed). Non-admin user with `canManage` |
| Logs and proxy | `ssh ai-helper` with `mealie-logs`, `ollama-log`, `traffic-tail` (last 5 requests), `proxy-start`, `proxy-stop` |
| Ollama | `http://192.168.0.178:11434` from the workstation |

Use `ai-helper` only, never the user's `ai-server` key. If access fails twice in a row, stop and report.

## Rules

- Touch only: the three import prompts, the default provider, the model of the existing `Ollama` provider, recipes listed in `tools/mealie-agent/runs/created.json`, and models named in this file.
- Never touch the user's own recipes, users, or other settings. Do not delete catalogue foods or units.
- Back up before every write (`mealie_api.py` does it, in `tools/mealie-agent/runs/`, git-ignored).
- Keep a change only if the mean of 3 runs improves and no step gets worse.
- Tune on `chili` and `cipate`. `carottes` and `macaronis` are only for the final check.
- Stop when both tuning recipes are perfect 3 times of 3, or 5 changes in a row bring no gain, or 25 changes were tried.
- The per-line proxy split needs the user's separate approval.

## How the import works (documented: read in the v3.31.0 source)

1. Compile: Mealie fetches the page. If it has JSON-LD, the text plus the JSON-LD is used with no model call.
2. `recipes.build-recipe`: one model call. Ingredients are plain text lines at this point.
3. `recipes.enrich-instructions`: one model call. Links ingredients to steps, durations, headings. A failure is ignored by Mealie.
4. Organizers: tags, categories and tools, only if some exist or creating them is allowed.
5. Ingredient parsing is a separate API call (`/api/parser/ingredients`). A wrong item count is an error.

Mealie never sends temperature or similar options, so they must be set in the Ollama model. Provider request params are query parameters and cannot turn thinking off. The proxy turns it off only for model names starting with `qwen`.

## Run log

Newest last. "Verified" means there is a run folder with the Mealie recipe and the matching proxy traffic.

### 2026-11-30: before the first real run

- A simulator was built first and dropped. Its scores are not evidence.
- Verified (API reads): v3.31.0, AI off, all prompts at Mealie's defaults, provider `Ollama` points to the proxy with `qwen3.5:4b`.
- Documented (page read): the chili's JSON-LD gives `totalTime` PT2H10M and 6 steps. Earlier notes said no total and about 8 paragraphs.
- Documented (`/api/show`): `qwen3.5:4b` ships with temperature 1 and presence_penalty 1.5. Whether this hurts in Mealie is to be tested.

### 2026-11-30: write test (step 1)

- Verified: the token can change the provider and default provider, run the provider test, save and reset a prompt. The test's requests (21:47:56, 21:47:59) appeared in the proxy traffic.
- AI is now **on** in Mealie (default provider `Ollama`). The first backup, `runs/backup-20261130-214755.json`, is the state to restore (AI off, default prompts).
- `ssh ai-helper proxy-start` starts the proxy but does not return. Run it with a timeout (20 s) and check with a provider test.
- Deleted from Ollama: the four models Claude created that the plan lists for removal. `simulate.py` and `prompts_default/` removed.

### 2026-11-30: baseline 1, default prompts, `qwen3.5:4b` (temperature 1)

Three runs each through Mealie, 4 model calls per run (build, enrich, organizers, parser), thinking off. Scores are points out of the total.

| Recipe | Build, 3 runs | Mean | Enrich, 3 runs | Mean | Parse, 3 runs | Mean |
|---|---|---|---|---|---|---|
| chili | 65, 57, 66 / 66 | 62.7 | 9, 12, 18 / 24 | 13.0 | 104, 103, 101 / 106 | 102.7 |
| cipate | 16, 44, 67 / 73 | 42.3 | no reference yet | - | 0, 0, 0 / 106 | 0 |

- Verified by hand on the third chili run: saved recipe, raw responses and score agree.
- The same prompts scored 10/66 on build in a trial import before these runs (`runs/first.json`). Run-to-run spread is large, so 3 runs cannot separate small gains on this model.
- Cipate: the parser call returned HTTP 500 in all 3 runs.
- Enrich failures: durations missing, and whole steps copied into `summary` (shown as a heading in Mealie).
- Cipate enrich is **not scored** (no reference), which is not the same as zero.

Correction after the baseline: the cipate enrich reference was added (ambiguous links are optional), and the scorer now accepts the catalogue's "œuf" for "oeuf". All saved runs are rescored with `rescore.py`, so use its output and not the numbers printed at run time. Baseline cipate enrich: 14, 28, 20 / 40 (mean 20.7).

A count mismatch makes Mealie fail the whole parse with a 500 (verified: sent 3 returned 2, 21 returned 20, 21 returned 25). It does not shift rows.

### 2026-11-30: row 1, archived `*_current` prompts (all three), `qwen3.5:4b`: rejected

- Chili: build 11, 6, 11 (mean 9.3), enrich mean 5.7, parse 0 in all runs. All worse than the defaults.
- Cipate: build 11, 14, 72 (mean 32.3), enrich 3, 3, 32 (mean 12.7). Parse worked in 2 of 3 runs, against 0 of 3 for the defaults.
- Parse depends on build in the same run, so these parse scores do not measure the parser prompt alone.
- Prompts were reset to the defaults.

### 2026-11-30: row 2, default prompts, `qwen3.5-mealie:4b` (temperature 0, presence_penalty 0, top_p 1): rejected by the rule

- Chili: build 45, 45, 45 / 66 (baseline mean 62.7), enrich 11 / 24 (13.0), parse 103 / 106 (102.7).
- Cipate: build 46 / 73 (42.3), enrich 23 / 40 (20.7), parse 0 in all runs (Mealie: expected 21, got 22).
- Verified repeatable: for each recipe, request and response hashes of all 4 calls are identical in the 3 runs (`inspect_runs.py "row 2"`).
- Better on cipate, worse on chili, so the keep rule rejects it. The expectation that the shipped sampling was the main problem is not supported with the default prompts.
- The build issues printed are section titles repeated on every item, which is a prompt-shaped defect. Temperature 0 is to be retested once with the best prompts.
- Three identical runs count as one measurement, not three. Other recipes are needed to judge this model.

### 2026-11-30: row 3, candidate build prompt, `qwen3.5:4b`: inconclusive, being rerun

| Recipe | Step | Baseline (3 runs) | Row 3 (3 runs) |
|---|---|---|---|
| chili | build /66 | 65, 57, 66 (62.7) | 66, 66, 54 (62.0) |
| chili | enrich /24 | 9, 12, 18 (13.0) | 19, 16, 14 (16.3) |
| chili | parse /106 | 104, 103, 101 (102.7) | 104, 101, 80 (95.0) |
| cipate | build /73 | 16, 44, 67 (42.3) | 54, 72, 71 (65.7) |
| cipate | enrich /40 | 14, 28, 20 (20.7) | 32, 23, 24 (26.3) |
| cipate | parse /106 | 0, 0, 0 (0) | 97, 80, 98 (91.7) |

- Read per recipe, the keep rule rejects it: chili build and parse are lower. The chili drop comes from one run where build lost 3 ingredients (18 of 21).
- The chili rows overlap, so 3 runs cannot settle it. Cipate looks much better, and its parser never failed (3 of 3 against 0 of 3).
- The "Expected 21, got 22" lines in the row 3 logs belong to row 2. `mealie-logs` returns the last 200 lines, not only this run.

Rule fixed before the rerun (3 more runs each of row 3 and baseline, 6 in total per configuration): keep the prompt if, with the two recipes added together, the mean of every step is at least the baseline's and build is higher. This replaces the per-recipe reading used for row 2, which row 2 also fails (build 105.0 -> 91.0).

### 2026-11-30 22:43: stopped by the user during the rerun

Row 3 rerun complete (6 runs per recipe). The baseline rerun was interrupted in its first import, so the baseline still has 3 runs. **Row 3 is undecided**: the comparison the rule asks for (6 against 6) does not exist.

| Mean | Baseline (3 runs) | Row 3 (6 runs) |
|---|---|---|
| chili build /66 | 62.7 | 60.7 (66, 66, 54, 47, 66, 65) |
| chili enrich /24 | 13.0 | 15.2 |
| chili parse /106 | 102.7 | 73.7 (104, 101, 80, 54, 0, 103) |
| cipate build /73 | 42.3 | 66.2 (54, 72, 71, 57, 71, 72) |
| cipate enrich /40 | 20.7 | 26.0 |
| cipate parse /106 | 0 | 86.8 (97, 80, 98, 95, 74, 77) |

- Cipate: row 3 is better and the parser worked 6 of 6 (baseline 0 of 3).
- Chili: row 3 **silently lost ingredients in 2 of 6 runs** (18 and 13 of 21, Mealie reports no error) and the parser refused 1 of 6 (sent 21, got 20). Baseline chili kept 21 of 21 in 3 of 3.
- The folder `runs/20261130-224335-chili` is the interrupted run. It has no score and `rescore.py` ignores it.

## Where things stand (read this to resume)

State after the stop, verified:

- No test process on the workstation, proxy stopped, no model loaded on the GPU.
- Mealie settings and prompts are identical to the first backup (AI off, default prompts, `qwen3.5:4b`). Only the user's own chili is in the recipe list, and `created.json` is empty.
- Added to Ollama and kept: `qwen3.5-mealie:4b`, `gemma3:4b`, `qwen2.5:7b`.
- Raw results are in `tools/mealie-agent/runs/`, which is git-ignored and exists only on the workstation. This file holds the summary.

Not achieved: no setup has been shown to beat the defaults on both recipes. Rows tried: 3 of 25.

Known weak points in the method:

- The candidate prompts were written with the simulator on chili, cipate, carottes and macaronis. Only a never-seen recipe is a clean check.
- `qwen3.5:4b` varies a lot from run to run, so 3 runs cannot show small gains.
- The parse score depends on build in the same run. The score counts points, so a silent ingredient loss is not penalised as much as it matters.
- The pooled keep rule was chosen after the first row 3 results were seen. The user has not confirmed it.

## Next steps

1. User decisions: pooled or per-recipe keep rule; add a hard rule (any lost ingredient rejects the setup); allow temperature 0 versions of `gemma3:4b` and `qwen2.5:7b`.
2. Restart: open the tunnel, `proxy-start` (20 s timeout), `mealie_api.py use-model qwen3.5:4b` (turns AI on), `status`, then `test`.
3. Run 3 more baseline imports per recipe (label `baseline: default prompts, qwen3.5:4b`), then decide row 3.
4. Planned rows: candidate enrich prompt, candidate parser prompt, temperature 0 with the best prompts, `gemma3:4b`, `qwen2.5:7b`.
5. Check carottes, macaronis and one never-seen recipe.
6. Finish: update `mealie-findings.md` (a count mismatch is an error, not a shift; the page does give a total time), `ai-experiments.md` (6 steps, not about 8), `ai-server-setup.md`, `current-state.md`, README and CLAUDE.md. **None of these has been updated yet.**

`run_chain.sh` was for this rerun only. Nothing from this work after `346eb7e` is committed.
