"""One iteration of the real loop, through Mealie. Needs the tunnel and MEALIE_TOKEN.

Records provider and prompts, imports the gold URL with AI, parses its ingredients,
collects Mealie and Ollama logs through ssh ai-helper, scores, and saves everything
to runs/<time>/. Change prompts or model with mealie_api.py between iterations.

    python tools/mealie-agent/loop.py [--keep]

Without --keep the imported recipe is deleted at the end (only that recipe).
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import score
from mealie_api import RUNS, Mealie, save

HERE = Path(__file__).resolve().parent


def ssh(command):
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "ai-helper", command],
                           capture_output=True, timeout=60)
        return r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    except Exception as e:
        return f"could not collect {command}: {e}"


def iso(seconds):
    return f"PT{int(seconds) // 60}M" if seconds else None


def to_model_shape(r):
    """Mealie recipe JSON -> the shape score.py expects. Field names unverified until the first live run:
    compare with recipe.json in the run folder if a whole category scores zero."""
    return {"name": r["name"], "description": r.get("description"),
            "recipe_yield": f"{r.get('recipeServings') or ''} {r.get('recipeYield') or ''}",
            "total_time": iso(r.get("totalTimeSeconds")), "prep_time": iso(r.get("prepTimeSeconds")),
            "perform_time": iso(r.get("performTimeSeconds")),
            "ingredients": [{"title": i.get("title"), "text": i.get("note") or i.get("display")}
                            for i in r.get("recipeIngredient") or []],
            "instructions": [{"title": s.get("title"), "text": s["text"]}
                             for s in r.get("recipeInstructions") or []],
            "notes": r.get("notes") or [], "nutrition": r.get("nutrition")}


def to_enrich_shape(r):
    number = {i.get("referenceId"): n for n, i in enumerate(r.get("recipeIngredient") or [], 1)}
    return [{"step": n, "duration": iso(s.get("durationSeconds")), "summary": s.get("summary"),
             "ingredients": [number.get(x.get("referenceId")) for x in s.get("ingredientReferences") or []]}
            for n, s in enumerate(r.get("recipeInstructions") or [], 1)]


def to_parse_shape(rows):
    return [{"quantity": x["ingredient"].get("quantity"), "note": x["ingredient"].get("note"),
             "unit": (x["ingredient"].get("unit") or {}).get("name"),
             "food": (x["ingredient"].get("food") or {}).get("name"),
             "substitutes": x["ingredient"].get("substitutions")} for x in rows]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", type=Path, default=HERE / "fixtures" / "chili.json")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    gold = json.loads(a.gold.read_text(encoding="utf-8"))
    out = RUNS / time.strftime("%Y%m%d-%H%M%S")
    m = Mealie()
    out.mkdir(parents=True)
    save(out / "settings.json", m.snapshot())

    recipe = parsed = None
    try:
        recipe = m.import_ai(gold["url"])
        save(out / "recipe.json", recipe)
        parsed = m.parse([i["text"] for i in gold["ingredients"]])
        save(out / "parsed.json", parsed)
    except Exception as e:
        print("FAILED:", e)
    finally:
        # traffic-tail only has data if Mealie's provider points at the proxy (:11435).
        for command in ("mealie-logs", "ollama-log", "traffic-tail"):
            (out / f"{command}.log").write_text(ssh(command), encoding="utf-8")

    for name, (got, total, issues) in (
            ("build", score.build(to_model_shape(recipe) if recipe else None, gold)),
            ("enrich", score.enrich(to_enrich_shape(recipe) if recipe else None, gold)),
            ("parse", score.parse(to_parse_shape(parsed) if parsed else None, gold))):
        print(f"{name}: {got}/{total}")
        for x in issues:
            print("   -", x[:170])
    print("saved:", out)
    if recipe and not a.keep:
        m.delete(recipe["slug"])


if __name__ == "__main__":
    main()
