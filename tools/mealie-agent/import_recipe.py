"""Import a recipe URL into Mealie with parsed ingredients: plain code first, the local model for the rest.

    python tools/mealie-agent/import_recipe.py URL --dry-run   # read the page, parse, show; create nothing
    python tools/mealie-agent/import_recipe.py URL             # import, parse, create missing foods, save
    python tools/mealie-agent/import_recipe.py --file urls.txt [--dry-run]   # one URL per line, # = comment

Several URLs: each is handled on its own, a failure does not stop the list, and a page already in
Mealie (same orgURL, query ignored) is skipped. A summary is printed at the end.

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


class Skip(Exception):
    """This URL cannot or should not be imported. Nothing was created for it."""


def same_page(url):
    """Compare URLs without query, fragment or final slash: "...burgers?exclusive=1" is "...burgers"."""
    return url.split("#")[0].split("?")[0].rstrip("/").lower()


def import_one(m, url, dry_run, known):
    """Import one URL. Returns the slug (or "(dry run)"). Raises Skip when nothing was created."""
    if same_page(url) in known:
        raise Skip(f"already in Mealie as {known[same_page(url)]}")
    # Read the page first, creating nothing: Mealie answers with a plain sentence, not a recipe, when it
    # cannot read one (verified 2026-12-01 on a subscriber-only Ricardo recipe, whose page data has no
    # ingredients or steps).
    page = m.call("POST", "/api/recipes/test-scrape-url", timeout=120, json={"url": url, "useOpenAI": False})
    if not isinstance(page, dict):
        hint = (" Subscriber-only recipes (?exclusive=1 on Ricardo) do not include their ingredients."
                if "exclusive" in url.lower() else "")
        raise Skip(f"Mealie could not read a recipe on this page: {page}.{hint}")
    if not page.get("recipeIngredient"):
        raise Skip(f"{page.get('name')}: the page has no ingredient list")
    if dry_run:
        lines = [" ".join(x.split()) for x in page.get("recipeIngredient") or []]
        recipe = {"slug": "(dry run)", "recipeIngredient": [{"note": x, "originalText": None} for x in lines]}
        print(f"{page.get('name')}: {len(lines)} ingredient lines (dry run, nothing created)")
    else:
        slug = m.call("POST", "/api/recipes/create/url", timeout=300,
                      json={"url": url, "includeTags": False, "includeCategories": False})
        recipe = m.get(slug)
        save(CREATED, {**m.created(), recipe["id"]: slug})
        save(RUNS / f"recipe-backup-{slug}-{time.strftime('%Y%m%d-%H%M%S')}.json", recipe)
        known[same_page(url)] = slug
        lines = [i["note"] for i in recipe["recipeIngredient"]]
        print(f"{recipe['name']}: imported as {slug}, {len(lines)} ingredient lines, "
              f"{len(recipe['recipeInstructions'])} steps")
    items = parse(lines)
    writeback.apply(m, recipe, items, write=not dry_run)
    return recipe["slug"]


def read_list(path):
    """One URL per line. Blank lines and lines starting with # are ignored."""
    text = open(path, encoding="utf-8-sig").read()
    return [x.strip() for x in text.splitlines() if x.strip() and not x.strip().startswith("#")]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("url", nargs="*", help="recipe URLs")
    ap.add_argument("--file", help="text file with one URL per line (# starts a comment)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    urls = a.url + (read_list(a.file) if a.file else [])
    if not urls:
        ap.error("give at least one URL, or --file")
    m = Mealie()
    known = {same_page(r["orgURL"]): r["slug"]
             for r in m.call("GET", "/api/recipes?perPage=-1")["items"] if r.get("orgURL")}
    results = []
    for n, url in enumerate(urls, 1):
        print(f"\n=== {n}/{len(urls)} {url}", flush=True)
        try:
            results.append(("imported" if not a.dry_run else "dry run", url, import_one(m, url, a.dry_run, known)))
        except Skip as e:
            print("skipped:", e)
            results.append(("skipped", url, str(e)))
        except (Exception, SystemExit) as e:  # one bad recipe must not stop the list
            print("FAILED:", e)
            results.append(("failed", url, str(e)[:200]))
    if len(urls) > 1:
        print("\nSummary")
        for status, url, detail in results:
            print(f"  {status:9} {url}  {detail}")
    if any(r[0] == "failed" for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
