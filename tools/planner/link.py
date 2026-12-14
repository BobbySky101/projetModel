"""Link Mealie Foods to Metro Products.

    python tools/planner/link.py terms      # write search-term files for the unlinked Foods
    python tools/planner/link.py link       # approve Metro Products for each unlinked Food

`terms` reads the recipe library from Mealie (needs the tunnel and MEALIE_TOKEN), keeps the
non-Staple Foods that have no Metro link yet, and writes their search terms in files of at most
--size terms (default 60, the collector's per-run cap) to tools/flyer/data/. Run each file with:

    python tools/flyer/metro_prices.py collect --terms FILE --max-terms 60

`link` shows, for each unlinked Food (most used first), the Products its search term found in the
Price collections of the last 7 days (for each term, the newest collection that searched it). Answer
with one or more numbers ("1 3"), "s" to skip, "staple" to mark it a Staple, or "q" to stop. Each
answer is saved to the Food's extras in Mealie at once, so a stopped run picks up where it left off.
When a recipe uses the Food by count ("1 oignon") and a chosen Product is not sold per unit, it
also asks for the grams per item.

A Food's search term is its name, or extras["metro_search"] when set. A Food is linked when
extras["metro"] holds product codes. It is a Staple when labelled Huiles, Épices or Condiments,
unless extras["staple"] is "true" or "false". See docs/meal-planner/mvp.md.
"""
import argparse
import csv
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE.parent / "flyer" / "data"
STAPLE_LABELS = {"Huiles", "Épices", "Condiments"}
MAX_AGE_DAYS = 7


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


def recent_rows(data_dir, today, days=MAX_AGE_DAYS):
    """norm(term) -> rows, from the newest collection of the last `days` days that searched that term."""
    collections = []
    for path in Path(data_dir).glob("metro-prices-*.csv"):
        m = re.fullmatch(r"metro-prices-(\d{4}-\d{2}-\d{2})(?:-(\d{4}))?\.csv", path.name)
        if not m:
            continue
        day = date.fromisoformat(m.group(1))
        if timedelta(0) <= today - day <= timedelta(days=days):
            collections.append(((day, m.group(2) or ""), path))   # a later run the same day has an HHMM suffix
    out = {}
    for _, path in sorted(collections):
        found = {}
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                found.setdefault(norm(row["term"]), []).append(row)
        out.update(found)
    return out


def parse_answer(text, n):
    """("link", [indexes]) | ("skip"|"staple"|"quit", None) | None when the answer is not understood."""
    t = text.strip().lower()
    if t in ("s", "skip"):
        return ("skip", None)
    if t == "staple":
        return ("staple", None)
    if t in ("q", "quit"):
        return ("quit", None)
    parts = t.replace(",", " ").split()
    if not parts or not all(p.isdigit() and 1 <= int(p) <= n for p in parts):
        return None
    return ("link", list(dict.fromkeys(int(p) - 1 for p in parts)))


def lines_of(food, recipes):
    return [i for r in recipes for i in r.get("recipeIngredient") or [] if (i.get("food") or {}).get("id") == food["id"]]


def count_lines(food, recipes):
    """Lines that use the Food by count: a quantity and no unit ("1 oignon")."""
    return sum(1 for i in lines_of(food, recipes) if (i.get("quantity") or 0) > 0 and not i.get("unit"))


def usage(food, recipes):
    used_in = sum(1 for r in recipes if any((i.get("food") or {}).get("id") == food["id"]
                                            for i in r.get("recipeIngredient") or []))
    seen = []
    for i in lines_of(food, recipes):
        q = i.get("quantity") or 0
        txt = f"{q:g} {(i.get('unit') or {}).get('name', '')}".strip() if q else "(no quantity)"
        if txt not in seen:
            seen.append(txt)
    return f"{used_in} recipe(s); used as: {', '.join(seen[:5])}"


def describe(n, row):
    price = f"{row.get('price')} $"
    if row.get("member_price"):
        price += f" (Moi {row['member_price']} $)"
    unit = f"{row.get('unit_price')} $/{row.get('unit_basis')}" if row.get("unit_basis") else ""
    bits = [row.get("name"), row.get("brand"), row.get("size")]
    warn = f"  [{row['warnings']}]" if row.get("warnings") else ""
    approx = " ~" if row.get("approx") else ""
    return f"  {n:>2}. {' | '.join(b for b in bits if b)}  --  {price}{approx}  {unit}{warn}"


def link_loop(foods, recipes, rows, ask, save, show=print):
    """Ask about each Food in turn. save(food, extras_updates) is called after each answer."""
    for k, f in enumerate(foods, 1):
        term = search_term(f)
        cands = rows.get(norm(term)) or []
        show(f"\n[{k}/{len(foods)}] {f['name']}  (search: {term!r}; {usage(f, recipes)})")
        if not cands:
            show("  no candidates in this week's collections: skipped")
            continue
        for n, row in enumerate(cands, 1):
            show(describe(n, row))
        while (ans := parse_answer(ask("  numbers, s, staple or q > "), len(cands))) is None:
            show(f"  answer with numbers from 1 to {len(cands)}, s, staple or q")
        action, picks = ans
        if action == "quit":
            return
        if action == "skip":
            continue
        if action == "staple":
            save(f, {"staple": "true"})
            continue
        chosen = [cands[i] for i in picks]
        upd = {"metro": ",".join(r["product_code"] for r in chosen)}
        if count_lines(f, recipes) and any(r.get("unit_basis") != "un" for r in chosen):
            while True:
                g = ask(f"  grams per {f['name']} (recipes use it by count; Enter to skip) > ").strip().replace(",", ".")
                if not g:
                    break
                try:
                    if float(g) > 0:
                        upd["grams_per_item"] = f"{float(g):g}"
                        break
                except ValueError:
                    pass
                show("  not a number")
        save(f, upd)


def save_extras(m, food, updates):
    """Merge `updates` into the Food's extras in Mealie, then read it back."""
    current = m.call("GET", f"/api/foods/{food['id']}")
    current["extras"] = {**(current.get("extras") or {}), **updates}
    m.call("PUT", f"/api/foods/{food['id']}", json=current)
    back = m.call("GET", f"/api/foods/{food['id']}").get("extras") or {}
    if any(back.get(k) != v for k, v in updates.items()):
        raise SystemExit(f"Mealie did not keep the extras of {food['name']}: {back}")
    print(f"  saved: {updates}")


def mealie():
    sys.path.insert(0, str(HERE.parent / "mealie-agent"))
    from mealie_api import Mealie

    return Mealie()


def load_library(m=None):
    m = m or mealie()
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


def cmd_link(args):
    rows = recent_rows(DATA_DIR, date.today())
    if not rows:
        raise SystemExit(f"No Price collection from the last {MAX_AGE_DAYS} days in {DATA_DIR}. Run one first.")
    m = mealie()
    recipes, catalogue = load_library(m)
    todo = [f for f in library_foods(recipes, catalogue) if not is_linked(f)]
    used = {f["id"]: sum(1 for r in recipes if lines_of(f, [r])) for f in todo}
    todo.sort(key=lambda f: -used[f["id"]])   # stable: by name within the same count
    print(f"{len(todo)} Foods to link. Answers are saved one at a time; q stops.")
    link_loop(todo, recipes, rows, ask=input, save=lambda f, upd: save_extras(m, f, upd))


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("terms", help="write search-term files for the unlinked Foods")
    t.add_argument("--size", type=int, default=60, help="terms per file (default 60)")
    sub.add_parser("link", help="approve Metro Products for each unlinked Food")
    args = ap.parse_args(argv)
    {"terms": cmd_terms, "link": cmd_link}[args.cmd](args)


if __name__ == "__main__":
    main()
