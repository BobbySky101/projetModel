# Mealie Findings

Each claim is marked **verified** (tested in this project, with the test named in `ai-experiments.md`, removed 2026-12-14, last version in commit `5b991b3`) or **documented** (from Mealie's docs, not yet tested here). Unverified guesses are labelled as such.

## What Mealie does (documented)

Source: https://mealie.io/documentation/getting-started/features/ (read 2026-11-28).

- Recipe import from a URL, paste of HTML or JSON, and "Import with AI" (accepts a URL, text or photos).
- Manual recipe editor.
- Meal plans with per-recipe servings, notes, planner rules and an iCal feed.
- Shopping lists, with recipes added as ingredients, check-off and labels.
- Foods and units catalogue, with merge and JSON export.
- HTTP API under `/api`, with long-lived tokens and interactive docs at `/docs`.
- Pantry or "on hand" quantities are **not mentioned** on the features page. Not verified in the UI.
- Licence: AGPL-3.0, per the repository README.

## AI features and providers (documented)

Source: https://mealie.io/documentation/getting-started/installation/ai-providers/ (read 2026-11-28).

- Any OpenAI-compatible API works. For Ollama the documented base URL is `http://localhost:11434/v1`.
- An API key is required even for Ollama, which ignores it.
- A **default provider must be set** before any AI feature works.
- Image and audio features need separate providers.
- AI is configured from the group settings, under the AI section. The page does not name the UI fields.
- Prompts can be customised from the AI section of group settings.

## Verified in this project

- **Installation:** v3.31.0 runs in Docker on the server and logs normally (see `ai-server-setup.md`).
- **Ollama connection:** Mealie reached Ollama at `http://127.0.0.1:11435/v1` (through the proxy) and at `:11434` directly. Both worked.
- **Prompt editing:** saving the parser prompt created a `PUT /api/groups/ai-providers/prompts/recipes.parse-recipe-ingredients` request (seen in the Mealie log).
- **Mealie logs show errors, not payloads.** To see what Mealie sends to the model, use the logging proxy.
- **Generator ("Import with AI") request:** a long system prompt (the recipe generator prompt) plus the full page text, about 6,750 tokens for the Ricardo chili page.
- **Ingredient parser request:** a list of strings in the user message. The output is `{"ingredients": [...]}` with `quantity`, `unit`, `food`, `note`, `substitutes`.
- **Batch parsing is fragile.** Models returned a different number of items from the input (see `ai-experiments.md` in commit `5b991b3`). Mealie seems to pair parser output with ingredients by position, so a count mismatch loses ingredients. This is an inference from the failures, not confirmed in Mealie's code.
- **Scraper versus AI:** the URL import on Ricardo worked through Mealie's scraper, which read the page's structured data. The AI ingredient parser then ran on the scraped lines. The earlier parser errors came after scraping, so the scraper succeeded.
- **Non-AI parser on French text:** after the AI provider was removed from the group settings, URL import used Mealie's non-AI parser. On the Ricardo chili (exported JSON, 2026-11-30):
  - Only 5 of 21 ingredients got a food. The other 16 kept the whole phrase in `note`.
  - Decimal commas broke quantities: "7,5 ml" became quantity 7.
  - Parentheses were treated as notes, and the metric value was often lost.
  - Units such as `gramme`, `millilitre`, `gousse` and `boîte` were created in French.
  - The source text is kept in `originalText`, so ingredients can be re-parsed or corrected.
  - Earlier, one import looked good to the user, but another left almost all ingredients in `note`. The cause is not yet known. Possible causes are the parser type setting or a language setting; neither was checked.
- **Times:** `prepTimeSeconds` (2700) and `performTimeSeconds` (5100) were correct. `totalTimeSeconds` was 7800 (45 + 85 minutes), which Mealie calculates by adding them. The source gives no total, so it should be empty.
- **Instruction sections:** section titles ("Chili", "Salade de maïs", "Oignon rouge mariné") were kept on the first step of each section.

## Foods, labels and tags (verified 2026-12-14, read-only API calls)

- `GET /api/foods` returns 593 foods. Each has `id`, `name`, `pluralName`, `aliases`, `description`, `extras`, `label`/`labelId`, `substitutions`, `recipeCount` and `householdsWithIngredientFood`.
- `extras` is empty on every food. **Verified 2026-12-14:** `PUT /api/foods/{id}` with the full food body and `extras: {"metro": "TEST"}` saved it, `GET` returned it, and a second `PUT` with the original body restored the food with no other field changed (one food, "mélange de légumes surgelés").
- `householdsWithIngredientFood` looks like the per-household "on hand" flag. **Unverified**: not seen in the UI.
- 485 foods have a label. The 20 labels are store aisles (Huiles, Épices, Condiments, Viande, Fruits & Légumes, …). A food has one label.
- The library has 5 recipes and no tags.
- Recipe times are in `totalTimeSeconds`, `prepTimeSeconds` and `performTimeSeconds` (integers, in seconds). The older `totalTime`, `prepTime` and `performTime` fields are present but `null` on all 5 recipes, even though the app shows times (verified 2026-12-14).
- The 7 main-ingredient tags (`Principal : …`) were created with `POST /api/organizers/tags`. `PATCH /api/recipes/{slug}` with `{"tags": [{id, name, slug}]}` sets a recipe's tags (verified 2026-12-14).
- Food merge done by hand, not with Mealie's merge: `PATCH /api/recipes/{slug}` re-points each line to the kept Food (the dropped words go first in the note), `PUT /api/foods/{id}` with `aliases: [{"name": ...}]` adds the old names as aliases, then `DELETE /api/foods/{id}`. All three verified 2026-12-14 on 28 Foods in 20 recipes; aliases read back. Backups in `runs/foods-backup-merge-*.json` and `runs/recipe-backup-*`.
- `PUT /api/foods/{id}` with the full Food and a new `labelId` sets its label; `extras` set the same way. Verified 2026-12-14 on 46 Foods: label and extras read back, no other field changed. Backup in `runs/foods-backup-labels-*.json`.
- Meal plans and shopping lists (verified 2026-12-14 on a test entry and a test list, both deleted after): `POST /api/households/mealplans` with `date`, `entryType: "dinner"`, `recipeId`, `recipeScale` saves the scale; `GET /api/households/mealplans?start_date=&end_date=` lists by date. `POST /api/households/shopping/lists` with `name`, then `POST /api/households/shopping/lists/{id}/recipe` with `[{recipeId, recipeIncrementQuantity}]` adds the recipe's Ingredients scaled (350 g x 1.5 = 525 g), each with its Food's label, and keeps a recipe reference. Before the first plan there were no meal plan entries and no shopping lists.

## Open questions

1. Why did one import keep ingredients in `note` while another parsed them? Check the parser type and language settings in the group settings.
2. Does Mealie v3.31 offer a parser setting that handles French better? Not checked.
3. Is there a pantry or on-hand feature? Not found on the features page. Foods carry `householdsWithIngredientFood` (see above), which may be it.
4. Should AI ingredient parsing come back, using the one-line-per-call proxy split described in `ai-experiments.md` (commit `5b991b3`)?
