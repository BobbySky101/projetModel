"""Import a recipe URL into Mealie with parsed ingredients: plain code first, the local model for the rest.

    python tools/mealie-agent/import_recipe.py URL --dry-run   # read the page, parse, show; create nothing
    python tools/mealie-agent/import_recipe.py URL             # import, parse, create missing foods, save

1. Mealie's normal URL import (no AI). With --dry-run, test-scrape-url instead, which creates nothing.
2. Each ingredient line goes through regex_parse.py. A line it may have misread (see doubtful) goes,
   with the other doubtful lines, in one call to the local model (direct.py: one required key per
   line, temperature 0, the neutral parser prompt).
3. writeback.py matches foods and units in the catalogue, creates missing foods, and saves.

Needs the Mealie tunnel (MEALIE_URL, MEALIE_TOKEN in .env) and Ollama at direct.OLLAMA.
Mealie's own AI settings are not used.
"""
import argparse
import re
import sys
import time

import direct
import regex_parse
import writeback
from mealie_api import CREATED, RUNS, Mealie, save

MODEL = {**direct.BASE}  # qwen3.5:4b, temperature 0, neutral prompt, keyed schema: best in the 2026-12-01 tests
UNIT_START = re.compile(r"^(litres?|cuill|tasses?|kg|ml|grammes?|onces?|livres?|pintes?|c\.)\b", re.I)


def doubtful(line, x):
    """Why the plain-code result may be wrong, or None. Kept simple and cautious."""
    food = x["food"] or ""
    if not food:
        return "no food"
    if x["quantity"] is None and re.match(r"^\s*\d", line):
        return "starts with a number but no quantity"
    if any(c.isdigit() for c in food):
        return "number left in the food"
    if re.search(r"\D\d+,\d", line):  # a decimal comma after the start: plain code splits at commas
        return "decimal comma inside the line"
    if UNIT_START.match(food):
        return "food starts with a unit"
    if len(food.split()) > 6 or " ou " in f" {food} " or "(" in food:
        return "long food, or an alternative"
    if x["quantity"] is None:
        return "no quantity"
    return None


def parse(lines):
    items = [regex_parse.parse_line(x) for x in lines]
    ask = [(n, why) for n, (line, x) in enumerate(zip(lines, items)) if (why := doubtful(line, x))]
    for n, why in ask:
        print(f"  line {n + 1} to the model ({why}): {lines[n]}")
    if ask:
        t = time.time()
        got, raw = direct.ask(MODEL, [lines[n] for n, _ in ask])
        if got is None:
            print("  model reply unusable, plain-code result kept:", raw.get("count_error"))
        else:
            for (n, _), g in zip(ask, got):
                items[n] = {k: g.get(k) for k in direct.FIELDS}
                items[n]["substitutes"] = items[n]["substitutes"] or []
                items[n]["unit"] = items[n]["unit"] or ""
            print(f"  model: {len(ask)} lines in {time.time() - t:.0f}s")
    print(f"  {len(lines) - len(ask)} lines by plain code, {len(ask)} by the model")
    return items


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    m = Mealie()
    if a.dry_run:
        page = m.call("POST", "/api/recipes/test-scrape-url", timeout=120, json={"url": a.url, "useOpenAI": False})
        lines = [" ".join(x.split()) for x in page.get("recipeIngredient") or []]
        recipe = {"slug": "(dry run)", "recipeIngredient": [{"note": x, "originalText": None} for x in lines]}
        print(f"{page.get('name')}: {len(lines)} ingredient lines (dry run, nothing created)")
    else:
        slug = m.call("POST", "/api/recipes/create/url", timeout=300,
                      json={"url": a.url, "includeTags": False, "includeCategories": False})
        recipe = m.get(slug)
        save(CREATED, {**m.created(), recipe["id"]: slug})
        save(RUNS / f"recipe-backup-{slug}-{time.strftime('%Y%m%d-%H%M%S')}.json", recipe)
        lines = [i["note"] for i in recipe["recipeIngredient"]]
        print(f"{recipe['name']}: imported as {slug}, {len(lines)} ingredient lines, "
              f"{len(recipe['recipeInstructions'])} steps")
    if not lines:
        raise SystemExit("no ingredient lines found: nothing to parse")
    items = parse(lines)
    writeback.apply(m, recipe, items, write=not a.dry_run)


if __name__ == "__main__":
    main()
