"""Put parsed ingredients back into a Mealie recipe this tool imported.

    python tools/mealie-agent/writeback.py plan SLUG RESULT.json      # show matches, write nothing
    python tools/mealie-agent/writeback.py patch-test SLUG            # change line 1, compare, restore
    python tools/mealie-agent/writeback.py write SLUG RESULT.json     # create missing foods, update

RESULT.json is a file from direct.py (runs/direct/...): its "items" are in the recipe's line order.
Foods are matched exactly after normalising case, accents, œ, apostrophes and a final s or x.
No match: the food is created (user decision, 2026-12-01) if its name is in the line; otherwise the
food stays in the note. Units are never created: no match keeps the unit in the note.
"""
import copy
import json
import sys
import time
import unicodedata

from mealie_api import RUNS, Mealie, save

CREATED_FOODS = RUNS / "created_foods.json"
UNIT_WORDS = {"c. a soupe": "cuillere a soupe", "c. a the": "cuillere a the", "c. a cafe": "cuillere a the",
              "boites": "boite", "litres": "litre"}


def key(text):
    t = (text or "").lower().replace("œ", "oe").replace("’", "'").strip()
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    return " ".join(t.split())


def stems(text):
    k = key(text)
    out = {k}
    if k.endswith(("s", "x")):
        out.add(k[:-1])
    return out


def index(entries, fields):
    idx = {}
    for e in entries:
        names = [e.get(f) for f in fields] + [a.get("name") for a in e.get("aliases") or []]
        for n in filter(None, names):
            for s in stems(n):
                idx.setdefault(s, e)
    return idx


def catalogue(m):
    foods = m.call("GET", "/api/foods?perPage=-1")["items"]
    units = m.call("GET", "/api/units?perPage=-1")["items"]
    return (index(foods, ("name", "pluralName")),
            index(units, ("name", "pluralName", "abbreviation", "pluralAbbreviation")))


def find(idx, text):
    k = key(text)
    k = UNIT_WORDS.get(k, k)
    return next((idx[s] for s in stems(k) if s in idx), None) if k else None


LINK = {"de", "d'", "du", "des", "a", "au", "aux", "la", "le", "les", "et"}


def words(text):
    return [w[:-1] if w.endswith(("s", "x")) and len(w) > 3 else w for w in key(text).split()]


def closest(foods, text):
    """Longest catalogue food that is the start of the name, the rest going to the note.

    "farine tout usage non blanchie" -> farine tout usage + "non blanchie" (user decision, 2026-12-01).
    Refused when the rest starts with a linking word: "pommes de terre" is not "pomme" + "de terre"."""
    have = words(text)
    best = None
    for f in {id(v): v for v in foods.values()}.values():
        fw = words(f["name"])
        if fw and have[:len(fw)] == fw and len(fw) < len(have) and (best is None or len(fw) > len(best[1])):
            best = (f, fw)
    if not best:
        return None, None
    rest = text.split()[len(best[1]):]
    if rest[0].lower().replace("’", "'").startswith(("d'", "de", "du", "des", "à", "au", "aux", "en ")) \
            and rest[0].lower() not in ("doux", "douce"):
        return None, None
    return best[0], " ".join(rest)


def sane(food, line):
    return (food and len(food.split()) <= 6 and not any(c.isdigit() for c in food)
            and key(food) in key(line))


def plan(m, recipe, items):
    foods, units = catalogue(m)
    rows = []
    for ing, x in zip(recipe["recipeIngredient"], items):
        line = ing.get("originalText") or ing["note"]
        food, unit, notes = find(foods, x["food"]), find(units, x["unit"]), [x.get("note") or ""]
        action = "match"
        if not food and x["food"]:
            food, left = closest(foods, x["food"])
            if food:
                action = "closest"
                if left:
                    notes.insert(0, left)
            else:
                action = "create" if sane(x["food"], line) else "note"
        if x["unit"] and not unit:
            notes.insert(0, x["unit"])
        rows.append({"line": line, "item": x, "food": food, "unit": unit, "action": action,
                     "note": "; ".join(n for n in notes if n)})
    return rows


def show(rows):
    for n, r in enumerate(rows, 1):
        f = (("~ " if r["action"] == "closest" else "") + r["food"]["name"]) if r["food"] else ("NEW: " + r["item"]["food"] if r["action"] == "create"
                                                  else "(in note) " + (r["item"]["food"] or ""))
        u = r["unit"]["name"] if r["unit"] else ("(in note) " + r["item"]["unit"] if r["item"]["unit"] else "")
        print(f"{n:2} {r['item']['quantity']!s:>6} | {u:22} | {f:38} | {r['note']}")


def merged(recipe, rows, new_foods):
    out = copy.deepcopy(recipe["recipeIngredient"])
    for ing, r in zip(out, rows):
        food = r["food"] or new_foods.get(key(r["item"]["food"]))
        ing.update({"quantity": r["item"]["quantity"] or 0, "unit": r["unit"], "food": food,
                    "note": r["note"] if food else "; ".join(filter(None, [r["item"]["food"], r["note"]])),
                    "originalText": ing.get("originalText") or ing["note"]})
    return out


def same_except_ingredients(a, b):
    skip = {"recipeIngredient", "updatedAt", "dateUpdated", "updateAt"}
    return [k for k in a if k not in skip and a[k] != b.get(k)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, slug = sys.argv[1], sys.argv[2]
    m = Mealie()
    recipe = m.get(slug)
    if recipe["id"] not in m.created():
        raise SystemExit(f"refused: {slug} was not created by this tool")
    save(RUNS / f"recipe-backup-{slug}-{time.strftime('%Y%m%d-%H%M%S')}.json", recipe)

    if cmd == "patch-test":
        test = copy.deepcopy(recipe["recipeIngredient"])
        test[0]["note"] = test[0]["note"] + " [test]"
        m.call("PATCH", f"/api/recipes/{slug}", json={"recipeIngredient": test})
        after = m.get(slug)
        print("line 1 now:", after["recipeIngredient"][0]["note"])
        print("other fields changed:", same_except_ingredients(recipe, after) or "none")
        print("referenceIds kept:", [i["referenceId"] for i in after["recipeIngredient"]]
              == [i["referenceId"] for i in recipe["recipeIngredient"]],
              "| count", len(after["recipeIngredient"]))
        m.call("PATCH", f"/api/recipes/{slug}", json={"recipeIngredient": recipe["recipeIngredient"]})
        print("restored:", m.get(slug)["recipeIngredient"] == recipe["recipeIngredient"])
        return

    items = json.loads(open(sys.argv[3], encoding="utf-8").read())["items"]
    apply(m, recipe, items, write=cmd == "write")


def apply(m, recipe, items, write):
    """Show the matches; with write, create the missing foods and update the recipe."""
    slug = recipe["slug"]
    if len(items) != len(recipe["recipeIngredient"]):
        raise SystemExit(f"refused: {len(items)} parsed items for {len(recipe['recipeIngredient'])} lines")
    rows = plan(m, recipe, items)
    show(rows)
    new = sorted({r["item"]["food"] for r in rows if r["action"] == "create"}, key=key)
    print("foods to create:", new or "none")
    if not write:
        return
    made = json.loads(CREATED_FOODS.read_text(encoding="utf-8")) if CREATED_FOODS.exists() else {}
    new_foods = {}
    for name in new:
        food = m.call("POST", "/api/foods", json={"name": name})
        made[food["id"]] = food["name"]
        new_foods[key(name)] = food
    save(CREATED_FOODS, made)
    body = merged(recipe, rows, new_foods)
    m.call("PATCH", f"/api/recipes/{slug}", json={"recipeIngredient": body})
    after = m.get(slug)
    print("other fields changed:", same_except_ingredients(recipe, after) or "none")
    print("referenceIds kept:", [i["referenceId"] for i in after["recipeIngredient"]]
          == [i["referenceId"] for i in recipe["recipeIngredient"]])
    for n, (x, a) in enumerate(zip(body, after["recipeIngredient"]), 1):
        if (x["quantity"], (x["food"] or {}).get("id"), (x["unit"] or {}).get("id")) != \
                (a["quantity"], (a["food"] or {}).get("id"), (a["unit"] or {}).get("id")):
            print(f"  line {n} differs after saving: sent {x['quantity']}, got {a['quantity']}")
    print("saved. display of each line:")
    for n, a in enumerate(after["recipeIngredient"], 1):
        print(f"  {n:2} {a['display']}")


if __name__ == "__main__":
    main()
