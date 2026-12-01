"""Score import results against a gold fixture. Each function returns (points, total, issues)."""


def norm(s):
    return " ".join((s or "").replace("’", "'").replace(" ", " ").split())


def minutes(v):
    import re
    if v == "null":
        return None
    if not isinstance(v, str):
        return v
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:0S)?", v)
    return int(m[1] or 0) * 60 + int(m[2] or 0) if m and (m[1] or m[2]) else v


UNITS = {"g": ["gramme", "grammes", "gram", "grams"],
         "ml": ["millilitre", "millilitres", "milliliter", "milliliters"],
         "kg": ["kilogramme", "kilogrammes", "kilogram", "kilograms"]}


def options(expected):
    """Accepted spellings. Catalogue names may differ from the text (g / gramme)."""
    out = expected.replace("œ", "oe").split("|")
    for u in list(out):
        out += UNITS.get(u, [])
    return out


def lower(value):
    # The catalogue spells "oeuf" as "œuf"; texts copied by the model are compared exactly elsewhere.
    return [norm(v).lower().replace("œ", "oe") for v in (value if isinstance(value, list) else [value])]


class Tally:
    def __init__(self):
        self.ok = self.total = 0
        self.issues = []

    def check(self, good, message):
        self.total += 1
        if good:
            self.ok += 1
        else:
            self.issues.append(message)

    def result(self):
        return self.ok, self.total, self.issues


def build(recipe, gold):
    """Name, yield, times, every ingredient and step (text and section), notes, no invented nutrition."""
    t = Tally()
    r = recipe or {}
    t.check(norm(r.get("name")) == norm(gold["name"]), f"name: {r.get('name')}")
    t.check(norm(r.get("description")) == norm(gold["description"]), f"description: {r.get('description')}")
    t.check(gold["yield"] in (r.get("recipe_yield") or ""), f"yield: {r.get('recipe_yield')}")
    for k in ("total_time", "prep_time", "perform_time"):
        t.check(minutes(r.get(k)) == gold[k], f"{k}: {r.get(k)}, expected {gold[k]} min")
    n = r.get("nutrition")
    t.check(recipe is not None and not (n and any(n.values())), f"nutrition invented: {n}")
    for key in ("ingredients", "instructions"):
        items = r.get(key) or []
        t.check(len(items) == len(gold[key]), f"{key}: {len(items)} items, expected {len(gold[key])}")
        for i, g in enumerate(gold[key]):
            it = items[i] if i < len(items) else {}
            t.check(norm(it.get("text")) == norm(g["text"]), f"{key}[{i + 1}]: {it.get('text')!r}")
            t.check(bool(it) and norm(it.get("title")) == norm(g["title"]),
                    f"{key}[{i + 1}] section: {it.get('title')!r}, expected {g['title']!r}")
    notes = [norm(x.get("text")) for x in r.get("notes") or []]
    for g in gold["notes"]:
        t.check(any(norm(g["text"]) in x for x in notes), f"note missing or altered: {g['text'][:60]}")
    return t.result()


def enrich(items, gold):
    """Ingredient links as a set per step, durations, and no made-up headings."""
    t = Tally()
    if gold["enrich"] is None:
        return 0, 0, ["no enrich gold for this recipe"]
    by = {x.get("step"): x for x in items or []}
    for n, g in enumerate(gold["enrich"], 1):
        x = by.get(n, {})
        ids = set(x.get("ingredients") or [])
        want, extra = set(g["ingredients"]), ids - set(g["ingredients"]) - set(g.get("optional", []))
        t.check(n in by and want <= ids, f"step {n}: missing links {sorted(want - ids)}")
        t.check(n in by and not extra, f"step {n}: extra links {sorted(extra)}")
        t.check(n in by and minutes(x.get("duration") or None) == g["duration"],
                f"step {n}: duration {x.get('duration')}, expected {g['duration']} min")
        t.check(n in by and not x.get("summary"), f"step {n}: invented heading {x.get('summary')}")
    return t.result()


def parse(items, gold):
    """Count must match (Mealie raises otherwise); then quantity, unit, food and note per row."""
    t = Tally()
    items = items or []
    t.check(len(items) == len(gold["parsed"]), f"COUNT {len(items)}, expected {len(gold['parsed'])} (errors in score.json say if Mealie refused it)")
    for i, (qty, unit, food, words) in enumerate(gold["parsed"]):
        x = items[i] if i < len(items) else {}
        # Mealie turns a null quantity into 0.
        t.check(bool(x) and abs((x.get("quantity") or 0) - qty) < 1e-6,
                f"row {i + 1}: quantity {x.get('quantity')}, expected {qty}")
        t.check(bool(x) and any(n in options(unit) for n in lower(x.get("unit"))),
                f"row {i + 1}: unit {x.get('unit')!r}, expected {unit or 'none'}")
        t.check(any(n in options(food) for n in lower(x.get("food"))),
                f"row {i + 1}: food {x.get('food')!r}, expected {food}")
        note = norm(x.get("note")).lower()
        t.check(bool(x) and all(w in note for w in words), f"row {i + 1}: note {x.get('note')!r} lacks {words}")
        line = norm(gold["ingredients"][i]["text"]).lower()
        # A substitute is legitimate only if the line itself offers it ("ou ...").
        bad = [s for s in x.get("substitutes") or [] if " ou " not in line or norm(str(s)).lower() not in line]
        t.check(bool(x) and not bad, f"row {i + 1}: invented substitutes {x.get('substitutes')}")
    return t.result()
