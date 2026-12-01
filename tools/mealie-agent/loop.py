"""Import recipes through the real Mealie, several times, and score what Mealie saved.

For each run: import the gold URL with AI, read the saved recipe, parse its own ingredient
lines, collect the proxy traffic and the Mealie and Ollama logs, score, delete the recipe.
Everything goes to runs/<time>-<recipe>/, with one summary line in runs/history.jsonl.

    python tools/mealie-agent/loop.py --label "what changed" [--runs 3] [--recipes chili cipate] [--keep]

Change prompts or the model with mealie_api.py between calls, one thing at a time.
Parsed ingredients are scored but not saved to the recipe, so the food catalogue is untouched.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import score
from mealie_api import RUNS, Mealie, save

HERE = Path(__file__).resolve().parent
STEPS = ("build", "enrich", "parse")


def ssh(command):
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "ai-helper", command],
                           capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        return r.stdout.decode("utf-8", "replace")
    except Exception as e:
        return f"could not collect {command}: {e}"


def traffic():
    out = []
    for line in ssh("traffic-tail").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def iso(seconds):
    return f"PT{int(seconds) // 60}M" if seconds else None


def to_build(r):
    """Saved Mealie recipe -> the shape score.build expects. Mealie adds " (n)" to duplicate names."""
    return {"name": re.sub(r" \(\d+\)$", "", r["name"]), "description": r.get("description"),
            "recipe_yield": f"{r.get('recipeServings') or ''} {r.get('recipeYield') or ''}",
            "total_time": iso(r.get("totalTimeSeconds")) or r.get("totalTime"),
            "prep_time": iso(r.get("prepTimeSeconds")) or r.get("prepTime"),
            "perform_time": iso(r.get("performTimeSeconds")) or r.get("performTime"),
            "ingredients": [{"title": i.get("title"), "text": i.get("note")} for i in r["recipeIngredient"]],
            "instructions": [{"title": s.get("title"), "text": s["text"]} for s in r["recipeInstructions"]],
            "notes": r.get("notes") or [], "nutrition": r.get("nutrition")}


def to_enrich(r):
    number = {i["referenceId"]: n for n, i in enumerate(r["recipeIngredient"], 1)}
    return [{"step": n, "duration": iso(s.get("durationSeconds")), "summary": s.get("summary"),
             "ingredients": [number.get(x["referenceId"], 0) for x in s.get("ingredientReferences") or []]}
            for n, s in enumerate(r["recipeInstructions"], 1)]


def names(x):
    """Every name of a food or unit, since Mealie swaps parsed ones for catalogue entries."""
    if not x:
        return [""]
    keys = ("name", "pluralName", "abbreviation", "pluralAbbreviation")
    return [x[k] for k in keys if x.get(k)] + [a["name"] for a in x.get("aliases") or []]


def to_parse(rows):
    return [{"quantity": x["ingredient"].get("quantity"), "note": x["ingredient"].get("note"),
             "unit": names(x["ingredient"].get("unit")), "food": names(x["ingredient"].get("food")),
             "substitutes": [s.get("note") for s in x["ingredient"].get("substitutions") or []]} for x in rows]


def one_run(m, name, label, keep):
    gold = json.loads((HERE / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))
    out = RUNS / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    out.mkdir(parents=True)
    snap = m.snapshot()
    save(out / "settings.json", snap)
    default = snap["settings"]["defaultProviderId"]
    model = next((p["model"] for p in snap["settings"]["providers"] if p["id"] == default), None)
    seen = {e["time"] for e in traffic()}
    recipe = parsed = None
    errors, sent = [], {}
    started = time.time()
    try:
        recipe = m.import_ai(gold["url"])
        save(out / "recipe.json", recipe)
        # traffic-tail keeps 5 entries and one run makes 4, so collect after each stage.
        sent.update((e["time"], e) for e in traffic() if e["time"] not in seen)
        parsed = m.parse([i["note"] for i in recipe["recipeIngredient"]])
        save(out / "parsed.json", parsed)
    except Exception as e:
        errors.append(f"{type(e).__name__}: {e}"[:300])
    seconds = round(time.time() - started)
    sent.update((e["time"], e) for e in traffic() if e["time"] not in seen)
    save(out / "traffic.json", list(sent.values()))
    for command in ("mealie-logs", "ollama-log"):
        (out / f"{command}.txt").write_text(ssh(command), encoding="utf-8")

    results = {"build": score.build(to_build(recipe) if recipe else None, gold),
               "enrich": score.enrich(to_enrich(recipe) if recipe else None, gold),
               "parse": score.parse(to_parse(parsed) if parsed else None, gold)}
    row = {"run": out.name, "label": label, "recipe": name, "model": model, "seconds": seconds,
           "model_calls": len(sent), "errors": errors,
           **{s: list(results[s][:2]) for s in STEPS}}
    save(out / "score.json", {**row, "issues": {s: results[s][2] for s in STEPS}})
    with open(RUNS / "history.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    if recipe and not keep:
        m.delete(recipe["slug"])
    print(f"{out.name} {model} {seconds}s calls={len(sent)} "
          + " ".join(f"{s} {row[s][0]}/{row[s][1]}" for s in STEPS), *errors, flush=True)
    if not sent:
        raise SystemExit("No proxy traffic for this run: not verified. Check the proxy and the tunnel.")
    return row, results


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--recipes", nargs="+", default=["chili", "cipate"])
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    m = Mealie()
    for name in a.recipes:
        rows = [one_run(m, name, a.label, a.keep) for _ in range(a.runs)]
        print(f"MEAN {a.label} {name}:", " ".join(
            f"{s} {sum(r[0][s][0] for r in rows) / len(rows):.1f}/{rows[0][0][s][1]}" for s in STEPS))
        for s in STEPS:
            for issue in rows[-1][1][s][2][:6]:
                print("   ", s, issue[:150], flush=True)


if __name__ == "__main__":
    main()
