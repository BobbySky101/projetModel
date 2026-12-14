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

### 2026-12-01: row 3 decided, kept (provisionally)

The baseline rerun (3 more runs per recipe) completes 6 against 6. Mean, all 6 runs:

| Step | Baseline chili | Row 3 chili | Baseline cipate | Row 3 cipate |
|---|---|---|---|---|
| build | 55.7/66 | 60.7 | 34.2/73 | 66.2 |
| enrich | 11.0/24 | 15.2 | 17.5/40 | 26.0 |
| parse | 64.3/106 | 73.7 | 14.5/106 | 86.8 |

- Every step is higher on each recipe and pooled, so pooled or per-recipe gives the same answer.
- Wrong ingredient count saved: baseline 3 of 12 runs (3, 24, 3 of 21), row 3 2 of 12 (18, 13). Neither is safe. A hard "no lost ingredient" rule would reject both.
- Parser 500: baseline 7 of 12, row 3 1 of 12.
- Caveat: the first 3 baseline runs and all row 3 runs are from 11-30, the other baseline runs from 12-01. The same baseline scored lower on 12-01 (chili build 48.7 against 62.7). On 11-30 runs alone, row 3 is lower on chili build and parse. Cause of the difference unknown (Mealie's container had been restarted). Row 4 replicates row 3's build today.

### 2026-12-01: row 4, candidate build + enrich prompts, `qwen3.5:4b`: not kept, user decision pending

6 runs per recipe, all on 12-01. The parser prompt is the default. Compared with row 3 (6 runs, 11-30):

| Step | Row 3 chili | Row 4 chili | Row 3 cipate | Row 4 cipate |
|---|---|---|---|---|
| build | 60.7/66 | 62.5 | 66.2/73 | 64.3 |
| enrich | 15.2/24 | 17.0 | 26.0/40 | 36.5 |
| parse | 73.7/106 | 93.5 | 86.8/106 | 75.3 |

- Enrich is better on both recipes. Pooled build is 126.8 against 126.9, and the cipate build and parse means are lower, so the keep rule as written rejects it. The enrich prompt runs after build and is not an input to the parser, so the differences on those steps cannot come from it (reasoning, not tested). The user decides whether the rule should judge only the steps a change can affect.
- Build replicates row 3 on the same day as the second half of the baseline (chili 62.5 against 48.7, cipate 64.3 against 26.0). The day difference does not explain the row 3 gain.
- Saved ingredient count right in 12 of 12 runs. Parser 500 in 1 of 12.
- Build defects seen: chili steps split into 21 and 15 (2 of 6 runs), section title repeated on every item and literal "null" titles (cipate), notes altered.
- Row 5 therefore starts from row 3 (enrich default).

### 2026-12-01: row 5, candidate build + parser prompts (enrich default), `qwen3.5:4b`: not kept, parser examples contaminated

6 runs per recipe. Row 3 (default parser, 11-30) for comparison:

| Step | Row 3 chili | Row 5 chili | Row 3 cipate | Row 5 cipate |
|---|---|---|---|---|
| build | 60.7/66 | 63.7 | 66.2/73 | 69.0 |
| enrich | 15.2/24 | 13.5 | 26.0/40 | 28.3 |
| parse | 73.7/106 | 105.7 | 86.8/106 | 102.2 |

- Passes the pooled rule (build 132.7 against 126.9, enrich 41.8 against 41.2, parse 207.9 against 160.5). Fails the per-recipe reading on chili enrich, which runs before the parser.
- Saved ingredient count right 12 of 12, parser 500 in 0 of 12.
- **The parse score is not clean.** The prompt's examples quote the chili's own lines (onions and beans exactly, bacon nearly), and the garlic examples resemble both recipes. The prompt was written with the answers in view. Row 6 repeats it with examples whose foods are in none of the four fixtures.

### 2026-12-01: row 6, candidate build + neutral-example parser prompts, `qwen3.5:4b`: kept (provisionally)

Same parser prompt as row 5, except that the examples use foods in none of the fixtures (`prompts/parse-recipe-ingredients-neutral.txt`). 6 runs per recipe.

| Step | Chili | Cipate | Pooled | Row 3 pooled |
|---|---|---|---|---|
| build | 60.0/66 | 68.3/73 | 128.3 | 126.9 |
| enrich | 14.3/24 | 29.3/40 | 43.6 | 41.2 |
| parse | 103.7/106 | 85.5/106 | 189.2 | 160.5 |

- The pooled rule keeps it. The user has not confirmed that rule, and per recipe chili build, chili enrich and cipate parse are lower.
- Without the leaked examples the parser is a little lower (chili 105.7 to 103.7). Cipate parse is 85.5 because one run of 6 got a parser 500. The other five average 102.6. Parser 500: 1 of 12.
- Remaining parser faults: an invented substitute repeating the second measurement, "gousses d'ail" kept whole, "Lait, pour badigeonner" and "Beurre, pour badigeonner" losing their food.
- Saved ingredient count right 12 of 12 in row 6, 36 of 36 in rows 4, 5 and 6. Row 3 had 10 of 12 with the same build prompt.

### 2026-12-01: rows 7 to 9, models with the row 6 prompts: row 9 interrupted

| Row | Model | Chili build/enrich/parse | Cipate build/enrich/parse |
|---|---|---|---|
| 6 (6 runs) | `qwen3.5:4b` | 60.0 / 14.3 / 103.7 | 68.3 / 29.3 / 85.5 |
| 7 (3 runs) | `qwen3.5-mealie:4b` (temperature 0) | 66 / 11 / 106 | 46 / 23 / 103 |
| 8 (3 runs) | `gemma3:4b` | 47.7 / 4.3 / 94.7 | 52.7 / 18.3 / 96.0 |
| 9 (3 chili, 1 cipate) | `qwen2.5:7b` | 42.3 / 12.0 / 67.7 | 46 / 19 / 96 |

- Row 7: rejected by the pooled rule (build 112.0 against 128.3). Scores identical in its three runs, so it is one measurement.
- Row 8: rejected. Row 9: incomplete, already lower on chili build.
- **Interrupted about 14:25 by the loss of the tunnel**, during run `20261201-142531-cipate`. That run has a score (build 37, 19 of 21 ingredients), but its parse score is an outage and not a result: ignore it, although `rescore.py` counts it. Left behind, to fix when the tunnel is back: Mealie's provider model is still `qwen2.5:7b` (the reset step could not run), AI on, row 6 prompts in place, and the test recipe `cipate-de-ricardo` (id in `created.json`) not deleted.

### 2026-12-01: user decisions

- Keep rule: **pooled** (the two recipes added together, no step's mean lower, build higher). It judges all steps. The proposal to judge only the steps a change can affect was not explicitly accepted.
- Hard rule: **any run that saves the wrong number of ingredients rejects the setup.** It rejects the defaults and row 3. Rows 5 and 6 pass (12 of 12).
- `qwen2.5:7b` is dropped. Row 10: row 6 plus the candidate enrich prompt, `qwen3.5:4b`, 6 runs per recipe.
- The row 9 leftovers were cleaned up (test recipe deleted, model back to `qwen3.5:4b`).

### 2026-12-01: row 10, row 6 plus candidate enrich prompt, `qwen3.5:4b`: rejected

6 runs per recipe: chili build 62.5 / enrich 17.7 / parse 65.5, cipate 65.5 / 33.7 / 74.3 (row 6: 60.0 / 14.3 / 103.7 and 68.3 / 29.3 / 85.5).

- Pooled build 128.0 against 128.3, parse 139.8 against 189.2 (parser 500 in 3 of 12), enrich 51.4 against 43.6. Hard rule: one cipate run saved 8 of 21.
- Same build and parser prompts as row 6, so row 6's parse mean was lucky. This row shows how far one configuration moves between sets.
- Rows 4 and 10 raise enrich each time (53.5 and 51.4 against 41.2 and 43.6). Not kept by the rule.
- **Leak in the build prompt:** "21 strings give 21 items". Both tuning recipes have 21 ingredients, so counts under this prompt are flattered. Saved counts for it: wrong in 3 of 60 runs (18, 13, 8). The "21" does not reach the parser.
- Raw replies (verified): losses are sections skipped or the list ended early (18: the last item repeated an earlier line). The chili's extra steps are sentences split out of one `HowToStep`.

### 2026-12-01: row 11, `prompts/build-recipe-complete.txt`, `qwen3.5:4b`: being run

Based on row 6 (enrich default, neutral parser). One change to the build prompt: the completeness rule for ingredients is rewritten (headings do not end the list, never skip a section) and "21 strings give 21 items" is removed. Nothing in it names a test recipe's food or number.

### 2026-12-01: normal import (`POST /api/recipes/create/url`), approved by the user

One import per recipe with AI off, one with AI on (default provider set, proxy running). Settings restored afterwards, test recipes deleted. Raw files: `runs/normal-*`.

| | Chili | Cipate |
|---|---|---|
| Time, AI off | 0.9 s | 0.9 s |
| Model calls, AI off and AI on | 0 and 0 | 0 and 0 |
| Ingredients / steps | 21/21, 6/6 | 21/21, 10/10 |
| Build score | 60/66 | 69/73 |
| Missing | 3 ingredient section titles, 3 notes | 2 ingredient section titles, 2 notes |

- All other build checks passed on both recipes, including ingredient texts, times, name, yield and step sections.
- With AI on, Mealie made no model call on a normal import.
- **`enrichNonAiImports` does not exist in this v3.31.0** (verified: absent from the whole OpenAPI file and from the settings response). It was only a field Claude's `mealie_api.py` sent; removed. Claude had told the user that Mealie's settings contain it.
- **Scorer flaw:** an answer with no links, durations or headings scores enrich 15/24 (chili) and 29/40 (cipate). Enrich means below those are worse than doing nothing: the baseline (11.0, 17.5) and row 6 on chili (14.3). Row 4 (17.0, 36.5) and row 10 (17.7, 33.7) are above on both. Compare enrich with that floor, not with zero.

### 2026-12-01: one line per parser request against one list (normal-import lines)

`parse_lines.py`, neutral parser prompt, `qwen3.5:4b`, lines taken from Mealie's normal import, 3 runs per mode and recipe. Nothing was saved to the recipes. Settings restored.

| | Chili /106 | Cipate /106 | Pooled | Failed requests | Seconds per recipe |
|---|---|---|---|---|---|
| line | 104, 105, 106 (105.0) | 99, 96, 101 (98.7) | 203.7 | 1 of 126 | 42 to 53 |
| list | 100, 102, 106 (102.7) | 104, 103, 100 (102.3) | 205.0 | 0 of 6 | 22 to 24 |

- No difference in score between the modes is shown (203.7 against 205.0, 3 runs). Line mode takes about twice as long.
- **The count mismatch also happens on a single line:** Mealie logged "Expected 1, got 2" for the one failure. The same line worked when sent again. It costs one line instead of the recipe.
- List mode had 0 failures in 6, but earlier rows failed up to 3 of 12 on the same prompt with lines from AI builds. Six runs cannot show that the list mode is safe.
- Remaining errors by kind: invented substitutes repeating the second amount ("1 lb"), "gousses d'ail" kept as the food (list mode), "pour badigeonner" lines given quantity 1 (line mode).
- **Not a model error:** the model answered "mélange 4 épices" and Mealie replaced it with its catalogue's "mélange cinq épices" (proxy traffic and response compared, one line). `score.py` charges it to the model.
- The user's two test recipes were kept at the user's request: `cipate-de-ricardo` and `chili-a-la-viande-chili-con-carne-le-meilleur-1` (both in `created.json`).

### 2026-12-01: normal import, then parse `recipeIngredient` outside Mealie and write it back

The user's design: AI-off URL import, take the ingredient lines, parse them with the local model called directly (`direct.py`, Ollama `/api/chat`), merge the result into the recipe, update the recipe (`writeback.py`). A plain-code parser (`regex_parse.py`) was added as a baseline, with the user's approval. Mealie's AI settings and prompts were not used.

**Count.** The output schema requires one key per line ("1" to "21"). With `qwen3.5:4b` at temperature 1, the count was right in 10 of 10 calls. Verified only for this model and Ollama 0.40.17.

**Screen** (chili and cipate, 42 lines, a line counts only if quantity, unit, food, note and substitutes are all right):

| Config | Change from base | Lines right /42 | Time per recipe |
|---|---|---|---|
| R | plain code, no model | 41 | instant |
| A | base: `qwen3.5:4b`, temperature 0, neutral parser prompt, keyed schema | 41 (2 identical runs) | 23 s |
| B | temperature 0.2 | 40, 41, 41 | 23 s |
| C | temperature 1 | 38, 36, 37 | 23 s |
| D | short prompt (`parse-short.txt`) | 36 (2 identical runs) | 25 to 31 s |
| E | one line per call | 37 (2 identical runs) | 43 s |
| F | `llama3.2` | 28, 29 | 16 s |
| G | `gemma3:4b` | 36 (2 identical runs) | 22 s |
| H | `qwen2.5:7b` | 38, 36 | 30 s |

- The plain-code parser was written after these recipes' answers had been seen. Two general bugs were fixed after its first run (a leading "1/2" read as 1, "500 ml à 625 ml"). Its rules were then frozen.
- Config I (a prompt fix from the failures) was skipped: A's only error is one copy slip ("épépiné" written "épiné").
- Tie at 41. The rule fixed beforehand gives the tie to the faster, the plain code.

**Holdout** (45 lines never used for tuning: carottes, macaronis, and two new recipes, red lentil soup 336 and molasses spice cake 10105, with answers written before any model call; lines read with `test-scrape-url`, which creates no recipe):

| Recipe | Plain code | `qwen3.5:4b` (A) |
|---|---|---|
| carottes | 9/10 ("2,5 cm" split at the comma) | 9/10 (food cut to "biftecks") |
| macaronis | 5/5 | 5/5 |
| lentilles | 10/11 ("litre" missing from its unit list) | 10/11 ("Sel et poivre" with no food) |
| melasse | 19/19 | 19/19 |

- Tie again, 43 of 45. Neither generalises worse than on the tuning recipes. The neutral prompt still mentions "2 oignons", which appears in three of the recipes (weak leak).

**Write-back** (plain-code result, on the two kept test recipes only, backup of each in `runs/recipe-backup-*`):
- PATCH with only `recipeIngredient` changes the ingredients and keeps every `referenceId`, but Mealie gives every step a new `id` (text, titles and times unchanged). Verified on cipate with one changed line, then restored.
- Food matching: exact name, plural or alias after normalising, then (user decision) the longest catalogue food that starts the name, the rest going to the note ("farine tout usage" + "non blanchie"). Refused when the rest starts with "de" or "à". A first version of this rule matched "pommes de terre" to "pomme" and was corrected before any write.
- 9 foods created, listed in `runs/created_foods.json`: cubes de veau à ragoût, grains de poivre noir moulus, lard salé, pommes de terre à chair jaune, rôti de palette de boeuf désossé, grains de maïs surgelés, petit oignon rouge, piment ancho moulu, sucre. No unit created.
- Result, read back: cipate 20 of 21 lines with a food and 17 with a unit, chili 20 and 18. `originalText` keeps the source line on all 42. Unlinked: "mélange 4 épices moulu" (digit) and the coriander line (over 6 words), both kept in the note.
- Display quirks from the catalogue, not the parse: 1.4 kg shows as "1 ²/₅ kilogrammes" (the unit is set to fractions), and "boîte" shows its plural as "cannes".
- The user's own chili was not touched. Mealie's AI was found turned on (default provider `Ollama`, via the stopped proxy) after Claude's last restore at 15:52. Claude did not change it.

### 2026-12-01: hybrid import command, `import_recipe.py`

    python tools/mealie-agent/import_recipe.py URL --dry-run   # test-scrape-url, parse, show; creates nothing
    python tools/mealie-agent/import_recipe.py URL             # normal import, parse, create missing foods, save

- Plain code (`regex_parse.py`) parses every line. A line is sent to `qwen3.5:4b` (temperature 0, neutral prompt, one key per line, one call for all such lines) when the plain-code result has no food, no quantity while the line starts with a number, a digit in the food, a decimal comma inside the line, a food starting with a unit word, more than 6 words, "ou", or a parenthesis.
- Then `writeback.apply` (same food rule as the write-back test) creates missing foods and saves.
- Dry runs (verified, no recipe created): carottes sent 2 of 10 lines to the model (6 s), lentilles 2 of 11 (3 s). The model fixed "1,25 litre de bouillon de poulet". It still gives "Sel et poivre" no food and cuts "biftecks de contre-filet de boeuf" to "biftecks", which would be created as a food.
- Several URLs (added 2026-12-02): `import_recipe.py --file urls.txt [--dry-run]`, one URL per line, `#` for comments, URLs can also be given on the command line. A URL already in Mealie (same `orgURL`, query string ignored) is skipped, a page Mealie cannot read is skipped before anything is created (subscriber-only Ricardo recipes have no ingredients in their page data, verified on 11149), and a failure does not stop the list. A summary is printed at the end. Dry run on 4 URLs verified: 1 parsed, 3 skipped with the right reason.
- First real run (verified, user's request): lentil soup 336, imported as `soupe-aux-lentilles-rouges-a-l-indienne` (in `created.json`). 9 lines by plain code, 2 by the model (2 s). 10 of 11 lines saved with a food, "Sel et poivre" as text. Foods created: "gingembre frais", "poudre de cari". `referenceId`s kept; steps got new ids as before.

## Current process (2026-12-01)

Recipes are imported with `import_recipe.py` (see "hybrid import command" above). Mealie's own AI import and the tuning loop are no longer used.

Files the process needs: `import_recipe.py`, `regex_parse.py`, `direct.py`, `writeback.py`, `mealie_api.py`, `prompts/parse-recipe-ingredients-neutral.txt`, and in the git-ignored `runs/`: `created.json`, `created_foods.json`, `recipe-backup-*`. For testing: `fixtures/`, `score.py` and `test_parse.py`.

Removed on 2026-12-01 (last version in commit `3186bba`): `loop.py`, `rescore.py`, `inspect_runs.py`, `run_chain.sh`, `parse_lines.py`, `test_score.py`, the build, enrich and leaked parser prompts, `tools/ai-proxy/`, `tools/prompts/` and `docs/archive/mealie_prompts/`. The raw run folders in `runs/` were deleted; `runs/backup-20261130-214755.json` (Mealie settings before the tests) was kept. The run log below keeps the old file names.

Removed on 2026-12-14 (last version in commit `5b991b3`): `direct.py run` and `probe` and their config table (A to H, R), `prompts/parse-short.txt`, `score.build` and `score.enrich`, the command line of `writeback.py` (`plan`, `patch-test`, `write`; `apply()` stays), and the Mealie AI commands of `mealie_api.py` (`status`, `pull-prompts`, `push-prompt`, `reset-prompt`, `use-model`, `restore`, `test`, `import-ai`). `mealie_api.py get` and `delete` stay. Commands in the sections below that use them need that commit.

## Where things stand on the tuning loop (historical, stopped)

Stopped by the user on 2026-12-01 about 15:05, at the start of row 11.

Verified after the stop:

- Mealie's version, settings and prompts are identical to the first backup (AI off, default prompts, `qwen3.5:4b`). No test process on the workstation. `proxy-stop` returned 0.
- (Later the same day: it is no longer in Mealie. Claude did not delete it.) **One orphan recipe:** `chili-a-la-viande-chili-con-carne-le-meilleur-1` (id `088bb448-caf9-4905-97cb-bd050ef96f43`, created 15:06:11). The server finished row 11's first import after the loop was stopped, so it is not in `created.json` and was **not deleted**. The user decides. The recipe without `-1` is the user's own.
- Row 11 has **no score**. Folder `runs/20261201-150448-chili` is incomplete.
- Raw results are in `tools/mealie-agent/runs/` (git-ignored, workstation only). This file holds the summary.

Rows tried: 10 of 25 (row 11 started, no result). **No setup qualifies under both of the user's rules.** Row 6 scores above the defaults on every step, but its build prompt saved the wrong ingredient count in 3 of 60 runs (rows 3, 4, 5, 6, 10), so the hard rule rejects it. Row 6's own 12 of 12 is not proof.

Known weak points in the method:

- The candidate prompts were written with the simulator on the test recipes and leaked content from them: parser examples (removed in the neutral version), and "21 strings give 21 items" in the build prompt (removed in `build-recipe-complete.txt`, untested). Other leaks have not been searched for, including in the enrich prompt. Only a never-seen recipe is a clean check.
- Run-to-run spread is large: rows 6 and 10 share build and parser prompts and their pooled parse means are 189 and 140. The baseline differed between days.
- Until row 10 the prompts were only swapped, not improved from the replies. Row 11 is the first change written from raw replies.
- The parse score depends on build in the same run. Points undercount a silent ingredient loss.
- `rescore.py` counts `20261201-142531-cipate`, whose parse score is an outage.

## Next steps

1. User: say whether the keep rule judges only the steps a change can affect.
2. Restart: open the tunnel with `-o ServerAliveInterval=30`, `proxy-start` (20 s timeout), `use-model qwen3.5:4b` (turns AI on), push `build-recipe-complete.txt` and `parse-recipe-ingredients-neutral.txt`, `status`, `test`.
3. Run row 11 again (6 per recipe) and look first for lost ingredients.
4. Then, one change at a time: steps split out of one `HowToStep`, repeated or "null" section titles, parser failures (read the raw parser replies first).
5. Check carottes, macaronis and one never-seen recipe.
6. Finish: update `mealie-findings.md` (a count mismatch is an error, not a shift; the page does give a total time), `ai-experiments.md` (6 steps, not about 8), `ai-server-setup.md`, `current-state.md`, README and CLAUDE.md. **None of these has been updated yet.**

`run_chain.sh` was for the first rerun only. The 2026-12-01 edits to this file and the two new prompt files are not committed.
