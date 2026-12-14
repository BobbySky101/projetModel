"""Score parsed ingredient lines against a gold fixture (used by test_parse.py through direct.full_rows)."""


def norm(s):
    return " ".join((s or "").replace("’", "'").replace(" ", " ").split())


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


def parse(items, gold):
    """Count must match (Mealie raises otherwise); then quantity, unit, food and note per row."""
    t = Tally()
    items = items or []
    t.check(len(items) == len(gold["parsed"]), f"COUNT {len(items)}, expected {len(gold['parsed'])}")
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
