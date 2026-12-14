"""Link Mealie Foods to Metro Products.

    python tools/planner/link.py terms      # write search-term files for the unlinked Foods

`terms` reads the recipe library from Mealie (needs the tunnel and MEALIE_TOKEN), keeps the
non-Staple Foods that have no Metro link yet, and writes their search terms in files of at most
--size terms (default 60, the collector's per-run cap) to tools/flyer/data/. Run each file with:

    python tools/flyer/metro_prices.py collect --terms FILE --max-terms 60

A Food's search term is its name, or extras["metro_search"] when set. A Food is linked when
extras["metro"] holds product codes. It is a Staple when labelled Huiles, Épices or Condiments,
unless extras["staple"] is "true" or "false". See docs/meal-planner/mvp.md.
"""
import argparse
import sys
import unicodedata
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE.parent / "flyer" / "data"
STAPLE_LABELS = {"Huiles", "Épices", "Condiments"}


def extras(food):
    return food.get("extras") or {}


def is_staple(food):
    override = str(extras(food).get("staple", "")).strip().lower()
    if override in ("true", "false"):
        return override == "true"
    return ((food.get("label") or {}).get("name")) in STAPLE_LABELS


def is_linked(food):
    return bool(str(extras(food).get("metro", "")).strip())


def search_term(food):
    """extras["metro_search"] or the name; "œ" written "oe", as the terms that found products on Metro were."""
    term = str(extras(food).get("metro_search") or "").strip() or food["name"]
    return term.replace("œ", "oe").replace("Œ", "Oe")


def norm(term):
    """Same rule as metro_prices.norm: case, accents and spaces ignored."""
    t = unicodedata.normalize("NFKD", term.casefold())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def library_foods(recipes, catalogue):
    """Non-Staple Foods used by at least one recipe, sorted by name, as the catalogue has them."""
    by_id = {f["id"]: f for f in catalogue}
    used = {(i.get("food") or {}).get("id") for r in recipes for i in r.get("recipeIngredient") or []}
    foods = [by_id[i] for i in used if i in by_id]
    return sorted((f for f in foods if not is_staple(f)), key=lambda f: norm(f["name"]))


def terms_for(foods):
    """Search term -> names of the Foods it covers. Terms equal after norm() are searched once."""
    out, seen = {}, {}
    for f in foods:
        t = search_term(f)
        key = seen.setdefault(norm(t), t)
        out.setdefault(key, []).append(f["name"])
    return out


def chunks(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def load_library():
    sys.path.insert(0, str(HERE.parent / "mealie-agent"))
    from mealie_api import Mealie

    m = Mealie()
    slugs = [r["slug"] for r in m.call("GET", "/api/recipes", params={"perPage": -1})["items"]]
    recipes = [m.get(s) for s in slugs]
    catalogue = m.call("GET", "/api/foods", params={"perPage": -1})["items"]
    return recipes, catalogue


def cmd_terms(args):
    recipes, catalogue = load_library()
    foods = library_foods(recipes, catalogue)
    todo = [f for f in foods if not is_linked(f)]
    terms = terms_for(todo)
    print(f"{len(recipes)} recipes, {len(foods)} non-Staple Foods, {len(foods) - len(todo)} linked, "
          f"{len(todo)} to link, {len(terms)} search terms")
    for t, names in terms.items():
        if names != [t]:
            print(f"  {t!r} covers {names}")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    parts = chunks(list(terms), args.size)
    for n, part in enumerate(parts, 1):
        path = DATA_DIR / f"search-terms-{date.today():%Y-%m-%d}-{n}.txt"
        path.write_text(f"# link.py terms, part {n} of {len(parts)}\n" + "\n".join(part) + "\n", encoding="utf-8")
        pages = "" if n == 1 else " --flyer-pages 0"
        print(f"{path.relative_to(HERE.parent.parent)}: {len(part)} terms\n"
              f"  python tools/flyer/metro_prices.py collect --terms {path.relative_to(HERE.parent.parent)} "
              f"--max-terms {args.size}{pages}")


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("terms", help="write search-term files for the unlinked Foods")
    t.add_argument("--size", type=int, default=60, help="terms per file (default 60)")
    args = ap.parse_args(argv)
    {"terms": cmd_terms}[args.cmd](args)


if __name__ == "__main__":
    main()
