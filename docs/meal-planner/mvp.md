# Meal Planner: Revised MVP

**Date:** 2026-11-28. Where this conflicts with the earlier documents in this folder, this one takes precedence.

## Goal

Cut the time spent deciding what to cook and where to shop, and learn to build an AI system along the way.

**Inputs:** your recipes, your current inventory, this week's flyer deals, usual prices, an adjustable budget.

**Output:** a varied dinner plan, a shopping list, and one recommended store (a second only when it clearly pays).

## Decisions

| Topic | Decision |
|---|---|
| Recipes | Personal library, added by form or URL. No Spoonacular or Edamam |
| Inventory | Maintained by the user; updated by one-tap "cooked" and "bought" actions |
| Budget | A setting, not a constant |
| Deals | Influence which recipes are chosen |
| Prices | Optional input; planning must work without them |
| Calculations | Python. The LLM never computes quantities or prices |
| Diet | No allergy or medical restriction today; revisit if the household changes |
| Interface | Local web page usable on a phone |
| Storage | SQLite |

## Adding recipes

Both methods open the same editable form. Nothing is saved until the user confirms it.

1. **Manual:** name, servings, time, tags, steps, and a box to paste ingredients one per line.
2. **URL:** read the page's structured recipe data (schema.org JSON-LD) and pre-fill the form.
3. **Fallback:** if the site blocks the request or has no structured data, the user pastes the text and the LLM fills the form. Blocks are not bypassed.

Keep the source URL and original ingredient text. Imported recipes are for personal use and are not republished.

## Weekly flow

1. Choose the number of dinners, portions, time limit and budget. Optionally type a request.
2. Filter recipes by the hard limits.
3. Rank by inventory used, deals, variety against recent weeks, then estimated cost.
4. Show the plan with a reason for each meal. Swap any meal in one tap.
5. Generate the list: required minus inventory.
6. Recommend a store.

## Price and deal sources

| Source | Use |
|---|---|
| Prices recorded by the user | Most trusted; builds the "usual price" |
| Deals entered by the user from a flyer | Reliable fallback, about 10–15 items that matter. Standalone Metro trial: `tools/flyer/flyer.py` |
| épiceries.ca API | Optional suggestions. Show the date; never treat old data as a current deal |
| Flipp scraping | Not used: its terms prohibit it |

Each price stores its source, store, observation date and, for deals, validity dates.

**Usual price** is the median of at least 3 non-promotional observations. With fewer, show "unknown".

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

| # | Deliver | Done when |
|---|---|---|
| 0 | Fix the Ollama client, router and packaging; make tests run | A real model returns text and `pytest` passes |
| 1 | Recipe form, URL import, SQLite | 25 recipes saved; median URL import under 2 minutes including review |
| 2 | Ingredient parsing and an evaluation set | 100 hand-labelled lines; at least 95% correct on quantity, unit and name |
| 3 | Inventory, plan, shopping list | Used for 2 real weeks, under 10 minutes per week |
| 4 | Deals, usual prices, store recommendation | Deal matches at least 90% precise on 50 checked items |
| 5 | Conversational agent | Completes 10 scripted requests without an unapproved save |

Milestone 3 is the first version that saves time. Do not start 4 before using it.

## Data model (through milestone 4)

`recipes`, `recipe_ingredients`, `ingredients`, `ingredient_aliases`, `inventory`, `meal_plans`, `planned_meals`, `shopping_list_items`, `stores`, `price_observations`, `settings`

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
| épiceries.ca history | 1, 1 and 7 observations for the three products checked; too thin for a usual price |
| Ollama | Unreachable from the workstation when tested |

Yields vary ("6 portion(s)", "30, environ", "4 à 6, pour l'apéro"), so servings must be editable.

## Stop or change direction if

- After 4 weeks it saves less than 20 minutes per week.
- Inventory has been wrong often enough that the list is no longer trusted. Replace it with a "do you have this?" checklist.
- An existing tool does the job. Mealie already offers recipe import, meal plans and shopping lists.
