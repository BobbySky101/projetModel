"""Offline checks of the scorer and the Mealie field mapping.

    python -m pytest -c NUL --rootdir . tools/mealie-agent/test_score.py
"""
import json
from pathlib import Path

import loop
import score

GOLD = json.loads((Path(__file__).parent / "fixtures" / "chili.json").read_text(encoding="utf-8"))


def recipe():
    ing = [{"title": i["title"], "note": i["text"], "referenceId": str(n)}
           for n, i in enumerate(GOLD["ingredients"], 1)]
    steps = [{"title": s["title"], "text": s["text"], "summary": "",
              "durationSeconds": (e["duration"] or 0) * 60 or None,
              "ingredientReferences": [{"referenceId": str(n)} for n in e["ingredients"]]}
             for s, e in zip(GOLD["instructions"], GOLD["enrich"])]
    return {"name": GOLD["name"] + " (1)", "description": GOLD["description"], "recipeServings": 8.0,
            "recipeYield": "", "totalTimeSeconds": 7800, "prepTimeSeconds": 2700, "performTimeSeconds": 5100,
            "recipeIngredient": ing, "recipeInstructions": steps, "notes": GOLD["notes"],
            "nutrition": {"calories": None}}


def parsed():
    rows = []
    for qty, unit, food, words in GOLD["parsed"]:
        rows.append({"ingredient": {"quantity": qty, "note": " ".join(words),
                                    "unit": {"name": "gramme" if unit == "g" else unit.split("|")[0]} if unit else None,
                                    "food": {"name": food.split("|")[0].capitalize()}, "substitutions": []}})
    return rows


def full(result):
    return result[0] == result[1], result[2]


def test_perfect_recipe_scores_full():
    assert full(score.build(loop.to_build(recipe()), GOLD)) == (True, [])
    assert full(score.enrich(loop.to_enrich(recipe()), GOLD)) == (True, [])
    assert full(score.parse(loop.to_parse(parsed()), GOLD)) == (True, [])


def test_failures_score_zero():
    for fn in (score.build, score.enrich, score.parse):
        assert fn(None, GOLD)[0] == 0


def test_defects_are_seen():
    r = recipe()
    r["recipeIngredient"][1]["title"] = "Chili"
    r["prepTimeSeconds"] = None
    assert len(score.build(loop.to_build(r), GOLD)[2]) == 2
    rows = parsed()
    del rows[17]
    assert "COUNT" in score.parse(loop.to_parse(rows), GOLD)[2][0]
