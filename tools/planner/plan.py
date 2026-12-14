"""Plan the week's Dinners: the cheapest set that follows the rules, then write it to Mealie.

    python tools/planner/plan.py                    # plan from tomorrow, ask the budget
    python tools/planner/plan.py --start 2026-12-21 --budget 60
    python tools/planner/plan.py --dry-run          # show the plan, write nothing

Rules (docs/meal-planner/mvp.md, ADR 0001):
  1. Keep recipes with exactly one main-ingredient tag ("Principal : ..."), prep time at most
     --prep-limit minutes (a recipe with no prep time is kept and flagged), and not in a Mealie
     meal plan during the 3 weeks before --start. Cooking time never excludes; over 2 h is flagged.
  2. Take the cheapest recipe of each tag by Used cost for --portions (costs.py); recipes with an
     Unpriced Ingredient rank after priced ones. Then the cheapest tags, one Dinner each.
  3. Show the Plan with a reason per Dinner, the Checkout cost (whole packages) and the budget.
     Swap a Dinner by number. Nothing is written until you answer y.
  4. Write one Mealie meal plan entry per day (dinner, scaled to --portions) and a shopping list
     with the Dinners' Ingredients, scaled the same way. Tick off what you have in Mealie.

Settings (Dinners, Portions, prep limit, last budget) are kept in tools/planner/settings.json.
"""
import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import costs  # noqa: E402
import link  # noqa: E402

SETTINGS = HERE / "settings.json"
DEFAULTS = {"dinners": 5, "portions": 4, "prep_limit": 120, "repeat_weeks": 3, "budget": None}
TAG_PREFIX = "Principal : "
LONG_COOK_SECONDS = 2 * 3600


def load_settings(path=SETTINGS):
    s = dict(DEFAULTS)
    if Path(path).exists():
        s.update(json.loads(Path(path).read_text(encoding="utf-8")))
    return s


def save_settings(path, settings):
    Path(path).write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main_tag(recipe):
    """The one main-ingredient tag without its prefix; None when there is none or more than one."""
    tags = [t["name"][len(TAG_PREFIX):] for t in recipe.get("tags") or [] if t["name"].startswith(TAG_PREFIX)]
    return tags[0] if len(tags) == 1 else None


def filter_recipes(recipes, recent, prep_limit):
    """(recipes kept, {reason: count} for the others)."""
    kept, dropped = [], {}
    for r in recipes:
        prep = r.get("prepTimeSeconds")
        if not main_tag(r):
            why = "no main-ingredient tag"
        elif prep and prep > prep_limit * 60:
            why = f"prep over {prep_limit} min"
        elif r["slug"] in recent:
            why = "cooked in the last 3 weeks"
        else:
            kept.append(r)
            continue
        dropped[why] = dropped.get(why, 0) + 1
    return kept, dropped


def rank(c):
    return (bool(c["unpriced"]), c["cost"])


def choose(cands, n):
    """The cheapest candidate of each tag, then the n cheapest of those. Sorted cheapest first."""
    best = {}
    for c in sorted(cands, key=rank):
        best.setdefault(c["tag"], c)
    return sorted(best.values(), key=rank)[:n]


def alternatives(cands, chosen, i):
    """Candidates that can replace chosen[i] without repeating a tag of the other Dinners."""
    others = {c["tag"] for k, c in enumerate(chosen) if k != i}
    taken = {c["slug"] for c in chosen}
    return sorted((c for c in cands if c["slug"] not in taken and c["tag"] not in others), key=rank)


def reason(c, cands):
    same = sorted((x for x in cands if x["tag"] == c["tag"]), key=rank)
    if len(same) == 1:
        return f"only {c['tag']} dinner"
    if same[0]["slug"] == c["slug"]:
        nxt = same[1]
        return f"cheapest {c['tag']} dinner (next: {nxt['recipe']['name']}, {nxt['cost']:.2f} $)"
    return f"your choice; cheapest {c['tag']} is {same[0]['recipe']['name']} at {same[0]['cost']:.2f} $"


def hours(seconds):
    h, m = divmod(round(seconds / 60), 60)
    return f"{h} h" + (f" {m:02d}" if m else "")


def flags(recipe, cost):
    out = []
    if not recipe.get("prepTimeSeconds"):
        out.append("no prep time")
    cook = recipe.get("performTimeSeconds") or 0
    if cook > LONG_COOK_SECONDS:
        out.append(f"long cook: {hours(cook)}")
    if cost["unpriced"]:
        out.append("unpriced: " + ", ".join(u["food"] for u in cost["unpriced"]))
    return out


def dinner_dates(start, n):
    return [start + timedelta(days=k) for k in range(n)]


def scale(recipe, portions):
    servings = recipe.get("recipeServings")
    return portions / servings if servings else 1


def recent_slugs(m, start, weeks):
    got = m.call("GET", "/api/households/mealplans", params={
        "start_date": (start - timedelta(weeks=weeks)).isoformat(),
        "end_date": (start - timedelta(days=1)).isoformat(), "perPage": -1})
    return {(e.get("recipe") or {}).get("slug") for e in got.get("items", [])} - {None}


def show_plan(chosen, cands, dates, portions, budget):
    print()
    for k, (c, d) in enumerate(zip(chosen, dates), 1):
        print(f"{k}. {d:%a %d %b}  {c['cost']:6.2f} $  {c['tag']:12} {c['recipe']['name']}")
        print(f"      {reason(c, cands)}")
        for f in flags(c["recipe"], c):
            print(f"      ! {f}")
    used = sum(c["cost"] for c in chosen)
    print(f"\nUsed cost: {used:.2f} $ for {portions} portions x {len(chosen)} Dinners")
    print(f"Checkout cost (whole packages, before what you have at home): {costs.checkout_cost(chosen):.2f} $")
    if budget:
        print(f"Budget: {budget:.2f} $" + (f"  OVER BUDGET by {used - budget:.2f} $" if used > budget else "  (fits)"))


def write_to_mealie(m, chosen, dates, portions, start):
    for c, d in zip(chosen, dates):
        m.call("POST", "/api/households/mealplans", json={
            "date": d.isoformat(), "entryType": "dinner", "recipeId": c["recipe"]["id"],
            "recipeScale": scale(c["recipe"], portions)})
    lst = m.call("POST", "/api/households/shopping/lists", json={"name": f"Épicerie {start.isoformat()}"})
    m.call("POST", f"/api/households/shopping/lists/{lst['id']}/recipe", json=[
        {"recipeId": c["recipe"]["id"], "recipeIncrementQuantity": scale(c["recipe"], portions)} for c in chosen])
    plans = m.call("GET", "/api/households/mealplans", params={
        "start_date": dates[0].isoformat(), "end_date": dates[-1].isoformat(), "perPage": -1})["items"]
    items = m.call("GET", f"/api/households/shopping/lists/{lst['id']}")["listItems"]
    print(f"Written to Mealie: {len(plans)} meal plan entries from {dates[0]} to {dates[-1]}, "
          f"shopping list '{lst['name']}' with {len(items)} items.")


def ask_budget(settings):
    last = settings.get("budget")
    while True:
        t = input(f"Budget this week{f' [{last:.2f} $]' if last else ' (Enter for none)'}: ").strip().replace(",", ".")
        if not t:
            return last
        try:
            return float(t.rstrip("$ "))
        except ValueError:
            print("  a number, like 60")


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    settings = load_settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", type=date.fromisoformat, default=date.today() + timedelta(days=1),
                    help="date of the first Dinner (default tomorrow)")
    ap.add_argument("--dinners", type=int, default=settings["dinners"])
    ap.add_argument("--portions", type=int, default=settings["portions"])
    ap.add_argument("--prep-limit", type=int, default=settings["prep_limit"], help="minutes")
    ap.add_argument("--budget", type=float, help="dollars; asked when left out")
    ap.add_argument("--dry-run", action="store_true", help="show the plan, write nothing")
    args = ap.parse_args(argv)

    rows = link.recent_rows(link.DATA_DIR, date.today())
    if not rows:
        raise SystemExit(f"No Price collection from the last {link.MAX_AGE_DAYS} days in {link.DATA_DIR}. Run one first.")
    by_code = costs.rows_by_code(rows)
    m = link.mealie()
    recipes, catalogue = link.load_library(m)
    costs.fresh_foods(recipes, catalogue)
    recent = recent_slugs(m, args.start, settings["repeat_weeks"])
    kept, dropped = filter_recipes(recipes, recent, args.prep_limit)
    cands = []
    for r in kept:
        c = costs.recipe_cost(r, by_code, args.portions)
        cands.append({**c, "tag": main_tag(r), "recipe": r})
    print(f"{len(recipes)} recipes, {len(kept)} kept" +
          "".join(f"; {n} {why}" for why, n in dropped.items()))

    budget = args.budget if args.budget is not None else ask_budget(settings)
    chosen = choose(cands, args.dinners)
    if len(chosen) < args.dinners:
        print(f"Only {len(chosen)} main-ingredient tags have a usable recipe: planning {len(chosen)} Dinners.")
    dates = dinner_dates(args.start, len(chosen))
    while True:
        show_plan(chosen, cands, dates, args.portions, budget)
        if args.dry_run:
            print("\n(dry run: nothing written)")
            break
        a = input("\ny = write to Mealie, a number = swap that Dinner, q = quit: ").strip().lower()
        if a == "q":
            print("Nothing written.")
            break
        if a == "y":
            write_to_mealie(m, chosen, dates, args.portions, args.start)
            break
        if a.isdigit() and 1 <= int(a) <= len(chosen):
            i = int(a) - 1
            alts = alternatives(cands, chosen, i)[:8]
            if not alts:
                print("  no other recipe fits without repeating a tag")
                continue
            for k, c in enumerate(alts, 1):
                note = "  (unpriced)" if c["unpriced"] else ""
                print(f"  {k}. {c['cost']:6.2f} $  {c['tag']:12} {c['recipe']['name']}{note}")
            p = input("  replace with (number, Enter to keep): ").strip()
            if p.isdigit() and 1 <= int(p) <= len(alts):
                chosen[i] = alts[int(p) - 1]
    if not args.dry_run:
        settings["budget"] = budget
        save_settings(SETTINGS, settings)


if __name__ == "__main__":
    main()
