"""Parse French recipe ingredient lines with plain rules, no model. Baseline for direct.py.

"450 g (1 lb) de cubes de veau, coupés" -> quantity 450, unit "g", food "cubes de veau",
note "(1 lb); coupés". Lines it cannot read keep everything in note.
"""
import re

UNITS = ["c. à soupe", "c. à thé", "c. à café", "kg", "g", "mg", "ml", "cl", "l", "lb", "oz", "tasses", "tasse",
         "boîtes", "boîte", "gousses", "gousse", "branches", "branche", "tranches", "tranche", "bottes", "botte",
         "feuilles", "feuille", "pincées", "pincée", "sachets", "sachet", "paquets", "paquet", "brins", "brin"]
NUM = r"\d+/\d+|\d+(?:[,.]\d+)?(?:\s+\d+/\d+)?"
UNIT = "|".join(re.escape(u) for u in UNITS)
LEAD = re.compile(rf"^\s*(?P<q>{NUM})(?:\s*(?:{UNIT})?\s*(?:à|-)\s*(?:{NUM}))?\s*(?:(?P<u>{UNIT})(?![\w]))?\s*(?P<rest>.*)$", re.I)
SECOND = re.compile(rf"^de\s+(?:{NUM})\s*(?:{UNIT})\b\s*(?:\([^)]*\))?\s*(?:chacune?s?)?\s*", re.I)


def number(text):
    total = 0.0
    for part in text.replace(",", ".").split():
        if "/" in part:
            a, b = part.split("/")
            total += float(a) / float(b)
        else:
            total += float(part)
    return total


def parse_line(line):
    line = " ".join(line.replace("’", "'").split())
    notes = []
    m = LEAD.match(line)
    if m and m["q"]:
        qty, unit, rest = number(m["q"]), m["u"] or "", m["rest"]
    else:
        qty, unit, rest = None, "", line
    # parentheses right after the amount: second measure, kept as note
    while rest.startswith("("):
        close = rest.find(")")
        if close < 0:
            break
        notes.append(rest[:close + 1])
        rest = rest[close + 1:].strip()
    # "2 boîtes de 540 ml (19 oz) chacune de haricots": the can size is a note
    s = SECOND.match(rest) if unit.lower().startswith("boîte") else None
    if s:
        notes.append(s.group(0).strip()[3:])
        rest = rest[s.end():]
    rest = re.sub(r"^(?:de |d'|du |des )", "", rest, flags=re.I)
    food, sep, after = rest.partition(",")
    for p in re.findall(r"\([^)]*\)", food):
        notes.append(p)
        food = food.replace(p, "")
    if after.strip():
        notes.append(after.strip())
    food = " ".join(food.split())
    if not food:
        return {"quantity": None, "unit": "", "food": "", "note": line, "substitutes": []}
    return {"quantity": qty, "unit": unit, "food": food, "note": "; ".join(notes), "substitutes": []}
