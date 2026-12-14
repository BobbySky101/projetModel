"""Used cost of every recipe in the library, from this week's Metro prices. Reads only.

    python tools/planner/costs.py                 # one line per recipe, cheapest first
    python tools/planner/costs.py --detail SLUG   # every Ingredient of one recipe, with its price

Used cost (docs/meal-planner/mvp.md, ADR 0001): for each Ingredient, the quantity the recipe uses
x the Food price, scaled to --portions (default 4) from the recipe's servings. Staples cost 0.
The Food price is the cheapest of the Food's linked Products once converted to what the line needs.

Metro side: the member price when shown; the regular price when the sale price is above it.
Products sold by weight use their price per kg; others use price / size ("907 g", "12 un");
Metro's own unit price is the fallback when the size can't be read.
Recipe side: g, kg, ml, L, tasse (250 ml), gousse (5 g); boîte and paquet use the size in the
note ("398 ml (14 oz)"); a quantity with no unit is a count of items. A line with no quantity
("au goût", "pour le service") costs 0, like a Staple. Food extras grams_per_item
and items_per_unit convert between counts and weights; ml and g are treated as equal ("ml as g").
"""
import argparse
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import link  # noqa: E402

LB = 453.592
RECIPE_UNITS = {"gramme": (1, "g"), "kilogramme": (1000, "g"), "millilitre": (1, "ml"), "litre": (1000, "ml"),
                "tasse": (250, "ml"), "gousse": (5, "g")}
PACKAGE_UNITS = {"boîte", "paquet"}
AMOUNT = r"(\d+(?:[.,]\d+)?)"
SIZE_UNITS = {"g": (1, "g"), "kg": (1000, "g"), "lb": (LB, "g"), "ml": (1, "ml"), "l": (1000, "ml")}
BASES = {"100g": (100, "g"), "kg": (1000, "g"), "g": (1, "g"), "100ml": (100, "ml"), "un": (1, "item")}


def num(text):
    try:
        return float(str(text).replace(",", ".").strip())
    except ValueError:
        return None


def parse_size(size):
    """(amount, "g"|"ml"|"item") for one Product, from Metro's size text; None when it can't be read."""
    s = (size or "").lower()
    m = re.search(AMOUNT + r"\s*x\s*" + AMOUNT + r"\s*(kg|g|lb|ml|l)\b", s)
    if m:
        f, base = SIZE_UNITS[m.group(3)]
        return num(m.group(1)) * num(m.group(2)) * f, base
    m = re.search(AMOUNT + r"\s*(kg|g|lb|ml|l)\b", s)          # a weight wins over a count: "6 unités - 375 g"
    if m:
        f, base = SIZE_UNITS[m.group(2)]
        return num(m.group(1)) * f, base
    m = re.fullmatch(AMOUNT + r"\s*(un|unités?|botte)", s.strip())
    if m:
        return num(m.group(1)), "item"
    if re.fullmatch(r"vendue? individuellement", s.strip()):
        return 1, "item"
    return None


def effective_price(row):
    """Member price when shown; regular price when the sale price is above it; else the shelf price."""
    if "sale price above regular" in (row.get("warnings") or "") and num(row.get("regular_price")):
        return num(row["regular_price"])
    return num(row.get("member_price")) or num(row.get("price"))


def product_rate(row):
    """(price per g | ml | item, base) for one Product row, or None."""
    eff = effective_price(row)
    if eff is None:
        return None
    if str(row.get("is_weighted")).lower() != "true":
        size = parse_size(row.get("size"))
        if size and size[0]:
            return eff / size[0], size[1]
    unit_price, basis = num(row.get("unit_price")), BASES.get(row.get("unit_basis") or "")
    if unit_price is None or basis is None:
        return None
    shelf = num(row.get("price"))
    scale = eff / shelf if shelf else 1           # Metro's unit price follows the shelf price
    return unit_price * scale / basis[0], basis[1]


def need(ing):
    """(amount, "g"|"ml"|"item") the line uses, or (None, why)."""
    q = ing.get("quantity") or 0
    if q <= 0:
        return None, "no quantity"
    unit = (ing.get("unit") or {}).get("name")
    if not unit:
        return q, "item"
    if unit in RECIPE_UNITS:
        f, base = RECIPE_UNITS[unit]
        return q * f, base
    if unit in PACKAGE_UNITS:
        m = re.search(AMOUNT + r"\s*(ml|g|kg|l)\b", (ing.get("note") or "").lower())
        if not m:
            return None, "package size not in the note"
        f, base = SIZE_UNITS[m.group(2)]
        return q * num(m.group(1)) * f, base
    return None, f"unit '{unit}' not handled"


def line_cost(needed, rates, food):
    """(cost, note) using the cheapest Product the need converts to; (None, why) when none does."""
    return best_rate(needed, rates, food)[:2]


def in_product_units(needed, pbase, food):
    """The need expressed in the Product's base (g, ml or Product units), or None without grams_per_item."""
    amount, base = needed
    extras = link.extras(food)
    gpi = num(extras.get("grams_per_item") or "")
    ipu = num(extras.get("items_per_unit") or "") or 1
    if base == pbase or {base, pbase} == {"g", "ml"}:
        return amount / ipu if pbase == "item" else amount
    if not gpi:
        return None
    return amount * gpi if base == "item" else amount / gpi / ipu


def best_rate(needed, rates, food):
    """(cost, note, index of the Product used) or (None, why, None)."""
    amount, base = needed
    extras = link.extras(food)
    gpi = num(extras.get("grams_per_item") or "")
    ipu = num(extras.get("items_per_unit") or "") or 1
    best, why = None, "no Product in a matching unit"
    for k, (rate, pbase) in enumerate(rates):
        note = ""
        if pbase == "item":
            rate = rate / ipu                       # price of one recipe item
        if base == pbase or {base, pbase} == {"g", "ml"}:
            cost, note = amount * rate, ("ml as g" if base != pbase else "")
        elif base == "item":                        # count needed, Product by weight
            if not gpi:
                why = "needs grams_per_item"
                continue
            cost = amount * gpi * rate
        else:                                       # weight needed, Product by count
            if not gpi:
                why = "needs grams_per_item"
                continue
            cost = amount / gpi * rate
        if best is None or cost < best[0]:
            best = (cost, note, k)
    return best if best else (None, why, None)


def recipe_cost(recipe, rows_by_code, portions=4):
    """Used cost for `portions`, with the priced and unpriced lines. rows_by_code: product code -> CSV row."""
    servings = recipe.get("recipeServings") or portions
    scale = portions / servings
    out = {"slug": recipe["slug"], "name": recipe["name"], "servings": servings, "cost": 0.0, "staples": 0,
           "lines": [], "unpriced": []}
    for ing in recipe.get("recipeIngredient") or []:
        food = ing.get("food")
        if not food:
            continue
        entry = {"food": food["name"], "note": ing.get("note") or ""}
        if link.is_staple(food):
            out["staples"] += 1
            out["lines"].append({**entry, "cost": 0.0, "how": "Staple"})
            continue
        codes = [c for c in str(link.extras(food).get("metro", "")).split(",") if c.strip()]
        priced = [(product_rate(rows_by_code[c]), rows_by_code[c]) for c in codes if c in rows_by_code]
        priced = [(rate, row) for rate, row in priced if rate]
        rates = [rate for rate, _ in priced]
        needed = need(ing)
        if needed == (None, "no quantity"):           # "au goût", "pour le service": priced like a Staple
            out["lines"].append({**entry, "cost": 0.0, "how": "no quantity: 0 $"})
            continue
        if not codes:
            why = "no Metro link"
        elif not rates:
            why = "linked Products not in this week's collections"
        elif needed[0] is None:
            why = needed[1]
        else:
            cost, why, k = best_rate(needed, rates, food)
            if cost is not None:
                cost *= scale
                out["cost"] += cost
                units = in_product_units(needed, rates[k][1], food) * scale
                out["lines"].append({**entry, "cost": cost, "how": why, "need": needed,
                                     "product": priced[k][1], "units": units, "food_obj": food,
                                     "scaled_need": (needed[0] * scale, needed[1]), "options": priced})
                continue
        out["unpriced"].append({**entry, "why": why})
        out["lines"].append({**entry, "cost": None, "how": why})
    return out


def package_cost(units, rate, row):
    """What buying `units` (in the Product's base) costs in whole packages of this Product.
    Sold by weight, or size unreadable: paid by the amount."""
    import math
    size = None if str(row.get("is_weighted")).lower() == "true" else parse_size(row.get("size"))
    if size and size[0]:
        return math.ceil(units / size[0] - 1e-9) * effective_price(row)
    return units * rate


def checkout_cost(costed):
    """Cost of whole packages for the priced lines of several recipe_cost() results together.

    The lines of one Food are added up, then each of its linked Products is tried and the one
    with the lowest total for whole packages is kept: the 2 lb bag, not the 5 lb one, for 1 carrot."""
    by_food = {}
    for c in costed:
        for ln in c["lines"]:
            if ln.get("product"):
                by_food.setdefault(ln["food_obj"]["id"], []).append(ln)
    total = 0.0
    for lines in by_food.values():
        food, options = lines[0]["food_obj"], lines[0]["options"]
        best = None
        for (rate, pbase), row in options:
            units = [in_product_units(ln["scaled_need"], pbase, food) for ln in lines]
            if any(u is None for u in units):
                continue
            cost = package_cost(sum(units), rate, row)
            best = cost if best is None else min(best, cost)
        total += best if best is not None else sum(ln["cost"] for ln in lines)
    return total


def fresh_foods(recipes, catalogue):
    """Recipe lines carry a copy of the Food from when the recipe was saved; use the catalogue's."""
    foods = {f["id"]: f for f in catalogue}
    for r in recipes:
        for i in r.get("recipeIngredient") or []:
            if i.get("food") and i["food"]["id"] in foods:
                i["food"] = foods[i["food"]["id"]]


def rows_by_code(rows_by_term):
    out = {}
    for rows in rows_by_term.values():
        for r in rows:
            out.setdefault(r["product_code"], r)
    return out


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--portions", type=int, default=4)
    ap.add_argument("--detail", metavar="SLUG", help="show every Ingredient of one recipe")
    args = ap.parse_args(argv)

    terms = link.recent_rows(link.DATA_DIR, date.today())
    if not terms:
        raise SystemExit(f"No Price collection from the last {link.MAX_AGE_DAYS} days in {link.DATA_DIR}.")
    by_code = rows_by_code(terms)
    recipes, catalogue = link.load_library()
    fresh_foods(recipes, catalogue)

    if args.detail:
        r = next((r for r in recipes if r["slug"] == args.detail), None)
        if not r:
            raise SystemExit(f"No recipe {args.detail!r}")
        c = recipe_cost(r, by_code, args.portions)
        print(f"{c['name']}: {c['cost']:.2f} $ for {args.portions} portions (recipe serves {c['servings']:g})")
        for ln in c["lines"]:
            cost = "   ----" if ln["cost"] is None else f"{ln['cost']:7.2f}"
            print(f"  {cost}  {ln['food']:32} {ln['how']}")
        return

    results = sorted((recipe_cost(r, by_code, args.portions) for r in recipes),
                     key=lambda c: (bool(c["unpriced"]), c["cost"]))
    print(f"Used cost for {args.portions} portions, Metro prices of the last {link.MAX_AGE_DAYS} days. "
          "Recipes with an Unpriced Ingredient come last.\n")
    for c in results:
        tags = next((r for r in recipes if r["slug"] == c["slug"]), {}).get("tags") or []
        tag = tags[0]["name"].replace("Principal : ", "") if tags else "-"
        miss = "" if not c["unpriced"] else "  unpriced: " + ", ".join(f"{u['food']} ({u['why']})" for u in c["unpriced"])
        print(f"{c['cost']:7.2f} $  {c['cost'] / args.portions:5.2f}/portion  {tag:12} {c['name'][:48]:48}{miss}")


if __name__ == "__main__":
    main()
