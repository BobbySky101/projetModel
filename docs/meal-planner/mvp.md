# Meal Planner: Revised MVP

**Date:** 2026-11-28, revised 2026-12-14 (planner design: prices, Mealie-first). Where this conflicts with the earlier documents in this folder, this one takes precedence. Terms are defined in `GLOSSARY.md`; the two lasting decisions are in `docs/adr/`.

## Goal

Cut the time spent deciding what to cook and where to shop, and learn to build an AI system along the way.

**Inputs:** your recipes, your current inventory, this week's flyer deals, usual prices, an adjustable budget.

**Output:** a varied dinner plan, a shopping list, and one recommended store (a second only when it clearly pays).

## Decisions

| Topic | Decision |
|---|---|
| Recipes | Personal library in Mealie, imported with `tools/mealie-agent/import_recipe.py`. No Spoonacular or Edamam |
| Inventory | None tracked (2026-12-14). The **On-hand check** replaces it: the user ticks off what they have in the Mealie shopping list. Mealie's `householdsWithIngredientFood` flag is not used |
| Budget | A setting, asked each week (last week's as default). If no plan fits, show the cheapest one marked over budget |
| Deals | Counted automatically: a deal lowers this week's Food price |
| Prices | Used to choose Dinners (2026-12-14): strict rules, then the cheapest plan by Used cost ([ADR 0001](../adr/0001-strict-rules-then-cheapest-by-used-cost.md)). Member (Moi) price when shown. Dinners with an Unpriced non-Staple rank last |
| Calculations | Python. The LLM never computes quantities or prices |
| Diet | No allergy or medical restriction today; revisit if the household changes |
| Interface | A command on the workstation that writes the Plan and shopping list into Mealie; the user works in Mealie's UI through the SSH tunnel. Phone access is wanted later |
| Storage | Mealie as much as possible. Recipes, foods, Plans and shopping lists in Mealie. Product links, Staple overrides and grams per item in each food's `extras` ([ADR 0002](../adr/0002-product-links-in-mealie-food-extras.md)). Prices are read from the Price collection CSVs of the last 7 days, the newest collection for each search term (a weekly collection is split into runs of at most 60 terms, 2026-12-14); SQLite is deferred until price history is needed (2026-12-14) |

## Adding recipes

Both methods open the same editable form. Nothing is saved until the user confirms it.

1. **Manual:** name, servings, time, tags, steps, and a box to paste ingredients one per line.
2. **URL:** read the page's structured recipe data (schema.org JSON-LD) and pre-fill the form.
3. **Fallback:** if the site blocks the request or has no structured data, the user pastes the text and the LLM fills the form. Blocks are not bypassed.

Keep the source URL and original ingredient text. Imported recipes are for personal use and are not republished.

## Weekly flow

Revised 2026-12-14.

0. Run a Price collection (Thursday), in runs of at most 60 terms (`tools/planner/link.py terms` writes the files). The planner refuses prices older than 7 days.
1. Settings: 5 Dinners, 4 Portions, 2-hour prep-time limit (Mealie's `prepTimeSeconds`), budget (defaults; saved locally).
2. Filter recipes: prep-time limit, Repeat window (3 weeks), one Main-ingredient tag per week. Cooking time (`performTimeSeconds`) never excludes a recipe. A recipe with no prep time is kept and flagged.
3. Pick the cheapest set by Used cost, scaled to Portions. Unpriced Dinners rank last.
4. Show the Plan with a reason per Dinner and the Checkout cost. A Dinner whose cooking time is over 2 hours is flagged ("long cook: 6 h") so it can be started early or swapped. Swap any Dinner by number. Nothing is written before confirmation.
5. Write the Plan as a Mealie meal plan and the Ingredients to a Mealie shopping list.
6. On-hand check: tick off what you have in Mealie's list.

Store recommendation is deferred: Metro is the only store.

## Price and deal sources

| Source | Use |
|---|---|
| Prices recorded by the user | Most trusted; builds the "usual price" |
| Deals entered by the user from a flyer | Reliable fallback, about 10–15 items that matter. The hand-typed trial `flyer.py` was replaced by `tools/flyer/metro_prices.py`, which reads Metro's flyer listing and searches (removed 2026-12-14, last version in commit `5b991b3`) |
| épiceries.ca API | Optional suggestions. Show the date; never treat old data as a current deal |
| Flipp scraping | Not used: its terms prohibit it |

Each price stores its source, store, observation date and, for deals, validity dates.

**Usual price** (median of at least 3 non-promotional observations) is deferred (2026-12-14): the planner uses only the latest week's prices.

**Food price** is the lowest unit price among the Food's linked Products: the member price when shown, otherwise the shelf price; rows flagged "sale price above regular" use the regular price. Units convert by weight, volume or count (count needs a hand-entered average weight per item). Spoon amounts are Unpriced. An Ingredient with no quantity ("au goût", "pour le service") costs 0, like a Staple (user decision 2026-12-14; it was Unpriced before, which ranked a Dinner last for a garnish). As built in `tools/planner/costs.py` (2026-12-14): a Product's price per g, ml or item comes from its size text ("907 g", "12 un"), or its price per kg when sold by weight, or Metro's unit price when the size can't be read; `gousse` = 5 g; `boîte` and `paquet` use the size in the note; ml and g are treated as equal. Foods labelled Huiles, Épices or Condiments are Staples unless overridden in `extras` (`"staple": "true"` or `"false"`).

## Where AI is used

| Feature | What it teaches | Safeguard |
|---|---|---|
| Parse "675 g (1 1/2 lb) de betteraves" | Structured output, evaluation | Schema validation, user review |
| Fill the form from pasted text | Extraction from untrusted content | User review; page text is never an instruction |
| Match an ingredient to a catalog entry or deal | Retrieval, then selection | May only choose among candidates or "none" |
| Understand a typed request | Tool calling | Same limits as the form |
| Explain and adjust a plan | Agent loop | Cannot save without approval |

Start with a rules-only baseline for each, then keep the LLM only where it scores better.

## Milestones

Revised 2026-12-14. Milestones 0–2 were overtaken by Mealie; prices moved from 4 into 3.

| # | Deliver | Status / done when |
|---|---|---|
| 0 | ~~Ollama client, router, packaging~~ | Superseded: that code was removed (commit `5b991b3`); the offline tests pass (18, 2026-12-14) |
| 1 | Recipe import into Mealie (`tools/mealie-agent/import_recipe.py`) | Done 2026-12-14: 36 recipes, 35 with one Main-ingredient tag (the cipâte is left untagged on purpose) |
| 2 | Ingredient parsing (`regex_parse.py`, model only for doubtful lines) | Built. The 100-line hand-labelled set (95% target) was not built |
| 3 | Product links (`link` command), Plan by Used cost, Mealie meal plan and shopping list | Built 2026-12-14 (`tools/planner/link.py`, `costs.py`, `plan.py`); 102 of 108 Foods linked. Done when used for 2 real weeks, under 10 minutes per week |
| 4 | Usual prices, more stores, store recommendation, Checkout-cost optimization | Only after 3 has been used |
| 5 | Conversational agent | Completes 10 scripted requests without an unapproved save |

Milestone 3 is the first version that saves time. Do not start 4 before using it.

## Data model (through milestone 4)

Revised 2026-12-14: Mealie as much as possible; one source of truth per kind of data.

| Where | Data |
|---|---|
| Mealie | Recipes, Ingredients, Foods, units, tags, meal plans (the Plan), shopping lists (the On-hand check). In each food's `extras` (string values): `metro` (product codes), `metro_search` (search term when the name searches badly), `staple` (`"true"`/`"false"`), `grams_per_item` (asked by `link.py link` when a recipe uses the Food by count and the Product is sold by weight), `items_per_unit` (recipe items in one Product sold per unit: 8 green onions per bunch, 10 celery stalks per head; default 1) |
| Files | Price collections (`tools/flyer/data/metro-prices-DATE.csv`), read directly by the planner. Planner settings (Dinners, Portions, time limit, last budget) in a small local file |
| SQLite | Deferred until price history is needed (usual price, milestone 4). The 2026-12-01 plan (`stores`, `price_observations`, `food_aliases` on `ai-server`) stands for then |

## Deferred

Product-level comparison across all stores, OR-Tools, waste cost modelling, nutrition, multiple profiles, LangGraph, recipe APIs.

## Feasibility evidence (2026-11-28)

| Test | Result |
|---|---|
| ricardocuisine.com | 6 of 6 recipe pages had structured ingredients, yield and time |
| budgetbytes.com | Both recipe pages in the sample had structured data |
| recettes.qc.ca, cinqfourchettes.com, allrecipes.com | Refused the automated request |
| troisfoisparjour.com | Inconclusive; only category pages were reached |
| épiceries.ca deals | Maxi, IGA and Metro items returned, but newest date was 2026-10-29 in every sample. Rechecked 2026-11-30: unchanged, and no Super C items |
| Metro flyer, Claude in Chrome | 2026-12-01, one supervised try: 12 deals read from the on-screen Dec 3–9 preview. First try (2026-11-30) met a maintenance page. Viewer says "Powered by tc"; no Flipp seen. Terms do not mention automation but restrict reproduction: unclear, the user chose to proceed. Accuracy not yet reviewed |
| Metro flyer PDF, local vision model | 2026-12-01: the PDF has no text (28 JPEG pages). Page 2 (held out), prompt v3, 12 tiles (`tools/flyer/vision_eval.py`, removed 2026-12-14, last version in commit `5b991b3`), wrong prices with no flag: `qwen3.5:4b` 2 (111 s); `qwen3-vl:4b-instruct` 1 (113 s, best); `qwen3-vl:8b-instruct` 1 best reading plus 2 bad rows (193 s, context 4096). Every model took the app-coupon price for the biscuits and kept the lottery ticket. The thinking tags of qwen3-vl ignore `think: false`: empty output or CPU spill. Setting `presence_penalty` to 0 on `qwen3.5:4b` (its default is 1.5) did not change the 2 errors. None meets the keep rule |
| épiceries.ca history | 1, 1 and 7 observations for the three products checked; too thin for a usual price |
| Ollama | Unreachable from the workstation when tested |

Yields vary ("6 portion(s)", "30, environ", "4 à 6, pour l'apéro"), so servings must be editable.

## Stop or change direction if

- After 4 weeks it saves less than 20 minutes per week.
- Inventory has been wrong often enough that the list is no longer trusted. Replace it with a "do you have this?" checklist.
- An existing tool does the job. Mealie already offers recipe import, meal plans and shopping lists.
