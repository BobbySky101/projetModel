"""Ingredient parser harness.

Reads a system prompt on stdin and runs the parser on the chili fixture in two modes:
  batch  - one call with all 21 lines, the way Mealie sends them
  single - one call per line, the proposed proxy split

For each run it reports the item count, how many rows keep their food from the
input line, how many quantities match the expected values, and how many foods
lost an accent or apostrophe. Temperature is 0, so the runs are repeatable but
may differ from Mealie's default settings.

stdin: optional first line "#model: <name>", then the system prompt.
Fixture: ~/ai-proxy/fixtures/chili_ingredients.txt (one ingredient line per line).

Server copy: ~/ai-proxy/parse_eval.py
Run from the workstation:
    Get-Content -Encoding utf8 tools\\prompts\\parse-ingredients.txt | ssh ai-helper parse-eval
"""
import json, sys, time, unicodedata, urllib.request

FIXTURE = "/home/maddodvapeur/ai-proxy/fixtures/chili_ingredients.txt"
URL = "http://127.0.0.1:11434/api/chat"
REPEATS = 3
DEFAULT_MODEL = "qwen3.5:4b"

# Expected quantity for each of the 21 lines, in page order.
EXPECTED_QTY = [115, 15, 900, 2, 2, 15, 10, 7.5, 5, 2.5, 625,
                2, 1, 150, 25, 0.5, 15, 1, 30, 2.5, 1]

SCHEMA = {"type": "object", "properties": {"ingredients": {"type": "array", "items": {
    "type": "object",
    "properties": {
        "quantity": {"type": "number"},
        "unit": {"type": "string"},
        "food": {"type": "string"},
        "note": {"type": "string"},
        "substitutes": {"type": "array", "items": {"type": "string"}}},
    "required": ["quantity", "unit", "food", "note", "substitutes"]}}},
    "required": ["ingredients"]}


def norm(s):
    """Lower case, no accents, straight apostrophes."""
    s = s.lower().replace("’", "'")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def call(model, system, lines):
    body = {"model": model, "stream": False, "think": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_predict": 2000},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": json.dumps(lines, ensure_ascii=False)}]}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=600))
    return json.loads(r["message"]["content"])["ingredients"]


def run_batch(model, system, lines):
    return call(model, system, lines), []


def run_single(model, system, lines):
    items, anomalies = [], []
    for i, line in enumerate(lines, 1):
        got = call(model, system, [line])
        if len(got) != 1:
            anomalies.append(f"line {i}: model returned {len(got)} items for one line")
        items.append(got[0] if got else {})
    return items, anomalies


def score(items, lines):
    issues = []
    aligned = qty_ok = accent_loss = 0
    if len(items) != len(lines):
        issues.append(f"count {len(items)} != {len(lines)}")
    for i, line in enumerate(lines):
        it = items[i] if i < len(items) else {}
        food = it.get("food") or ""
        if food and norm(food) in norm(line):
            aligned += 1
            if food.replace("’", "'").lower() not in line.replace("’", "'").lower():
                accent_loss += 1
                issues.append(f"row {i+1}: accent or apostrophe lost in '{food}'")
        else:
            issues.append(f"row {i+1}: food '{food}' does not come from this line")
        q = it.get("quantity")
        expected = EXPECTED_QTY[i] if i < len(EXPECTED_QTY) else None
        if q is not None and expected is not None and abs(float(q) - expected) < 1e-6:
            qty_ok += 1
        else:
            issues.append(f"row {i+1}: quantity {q}, expected {expected}")
    return aligned, qty_ok, accent_loss, issues


def main():
    raw = sys.stdin.read()
    lines_in = raw.splitlines()
    model, system = DEFAULT_MODEL, raw
    if lines_in and lines_in[0].startswith("#model:"):
        model = lines_in[0].split(":", 1)[1].strip()
        system = "\n".join(lines_in[1:])
    with open(FIXTURE, encoding="utf-8") as f:
        lines = [l for l in f.read().splitlines() if l.strip()]

    print(f"model={model} lines={len(lines)} repeats={REPEATS} temperature=0")
    for mode, fn in [("batch", run_batch), ("single", run_single)]:
        for rep in range(1, REPEATS + 1):
            t0 = time.time()
            try:
                items, anomalies = fn(model, system, lines)
            except Exception as e:
                print(f"{mode:6} run{rep}: ERROR {str(e)[:150]}")
                continue
            elapsed = time.time() - t0
            aligned, qty_ok, accent, issues = score(items, lines)
            print(f"{mode:6} run{rep}: items={len(items)} aligned={aligned}/{len(lines)} "
                  f"qty_ok={qty_ok}/{len(lines)} accent_loss={accent} time={elapsed:.0f}s")
            for s in (anomalies + issues)[:8]:
                print("     -", s)


if __name__ == "__main__":
    main()
