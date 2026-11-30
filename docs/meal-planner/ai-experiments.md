# AI Experiments Log

A dated record of tests on the home AI server, what each showed, and the decisions taken. Setup details are in `ai-server-setup.md`, Mealie-specific findings are in `mealie-findings.md`.

Test recipe used throughout: Ricardo "Chili à la viande (chili con carne) (le meilleur)". The page has 21 ingredient lines in three sections (Chili: 13, Salade de maïs: 4, Oignon rouge mariné: 4), about 8 instruction paragraphs, prep 45 min, cook 1 h 25 min, 8 servings, no nutrition table.

---

## 2026-11-28: First connection

- Ollama was unreachable from the workstation until the SSH tunnel was started.
- **Verified:** after the tunnel, `/api/tags` listed `qwen3.5:4b`, `llama3.2:latest`, `qwen2.5-coder:1.5b-base` and `nomic-embed-text:latest`.

## 2026-11-29: Basic model behaviour

- **Verified:** `qwen3.5:4b` answered "OK" in about 2.2 seconds, including model load.
- **Verified:** thinking mode can be turned off per request with `"think": false` on the native `/api/chat` endpoint. Ollama's log then showed `thinking = 0`.
- **Verified:** a three-line ingredient test with `format: "json"` returned one object with repeated keys, not a list. The output had the right values but the wrong shape.
- **Verified:** using a JSON schema as `format` fixed the shape. The output was a list, with numeric quantities and separate units.
- **Verified:** the full page through the same schema and rules gave 21 items for the 21 ingredient lines, and ignored the page's other text. Output used 733 tokens and finished with `done_reason: stop`.
- **Verified:** Mealie's import with the default 4096 context failed with `LengthFinishReasonError`. Prompt tokens were 6,757 and completion was cut off at 1,435.
- **Verified:** with `OLLAMA_CONTEXT_LENGTH=8192` the request was accepted, but the output still ran out.
- **Verified:** with 16384 context and thinking on, `qwen3.5:4b` produced 37,895 characters of reasoning and no answer (finish: length).
- **Verified:** with thinking off, `qwen3.5:4b` finished in 1,210 tokens and `llama3.2` in 1,512 tokens.

**Decision:** keep `qwen3.5:4b` only with thinking off. Raise the context to 16384.

## 2026-11-29: Recipe generator ("Import with AI") quality

Compared against the page:

| Field | Source | Qwen, thinking off | llama3.2 |
|---|---|---|---|
| Ingredients | 21 lines | 1 empty item | 18 items, food name put in `title` |
| Instructions | 8 paragraphs | 1 empty item | 6 items, section title repeated |
| prep / perform time | 45 min / 85 min | correct | correct |
| total time | empty (no total stated) | 85 min (copied cook time) | 130 min (added the two) |
| nutrition | empty (none on page) | None | invented values |

- **Decision:** neither model is reliable for the generator. Llama invented nutrition, which is not acceptable.
- Later Qwen runs with the proxy's reasoning setting produced a structured recipe, with the same ingredient problem. The generator grouped each section into one text block, so 3 blocks went to the parser instead of 21 lines.

## 2026-11-30: Ingredient parser (batch)

Mealie sends the whole ingredient list to the parser in one request.

- **Verified:** with the section blocks (3 inputs), Qwen returned 21 items. Mealie cannot pair 3 inputs with 21 outputs, so the ingredients were dropped.
- **Verified:** with the 21 single lines from URL import, Qwen (thinking off) returned 20. It dropped "1 petit oignon rouge, émincé", and the rows after it were shifted.
- **Verified, over 5 runs with `llama3.2`:** item counts were 22, 22, 21, 22, 21. Rows were misaligned in 4 of 5 runs (the 21-item run with no misalignment was run 3). Food names were corrupted, for example "béuf" and "bouf".

**Decision:** batch parsing by a model is not reliable. Counting has to happen in code. The proposed fix is a proxy that sends each line to the model separately and reassembles the results in order. This was not built yet.

## 2026-11-30: Non-AI parser

After removing the AI provider from the group settings, Mealie used its built-in parser for URL import.

- **Verified:** one import looked good to the user. A later import (exported JSON, reviewed) had food on only 5 of 21 ingredients. The rest kept the whole phrase in `note`.
- **Verified:** decimal commas broke quantities. Parentheses were treated as notes, and the metric value was often lost.
- **Verified:** the text is kept in `originalText`, so ingredients can be re-parsed.
- **Verified:** `totalTimeSeconds` was 7800, the sum of prep and cook time. The source gives no total.
- **Open:** why one import was fine and another was not. The parser type and language settings were not checked.

**Decision (provisional):** the non-AI parser is not good enough for French recipes without manual correction. AI parsing is worth retrying, but only through the per-line proxy split.

---

## 2026-11-30: Assistant access to the server

Not an AI model test, but it changes how tests can be run. Before this, the assistant's SSH key was refused, so every server command was pasted by hand.

- Diagnosis: the assistant's shell offered its key, and the server refused it. The server had no agent for the assistant, and the default key was not the one the server trusted.
- Setup: a separate key with a restricted entry in `authorized_keys` that runs only `~/ai-helper/run.sh` (see `ai-server-setup.md`).
- First failure: the `authorized_keys` line was missing the key type (`ssh-ed25519`), so the server ignored it. Adding the type fixed it.
- **Verified:** `ssh ai-helper mealie-status` returns the Mealie container status. `ssh ai-helper rm-everything` is refused, and the command exits with status 1.

## Open items

1. Check the Mealie parser type and language settings, and find out why the same import behaved differently.
2. Build the per-line proxy split for the AI parser, then test it on the chili recipe. Expected result: 21 items in order, with food and quantity on each.
3. Decide whether the generator ("Import with AI") is worth keeping. The URL import path is currently more reliable.
4. Check whether the Spoonacular key in `.env.example` is real, and rotate it if it is.
5. Pantry or on-hand tracking: not found in Mealie's features. Decide whether to build it outside Mealie.
