"""Ask the local model to parse ingredient lines (used by import_recipe.py for doubtful lines).

Also holds the fixture helpers that test_parse.py uses to score regex_parse.py.
The model settings in BASE were the best in the 2026-12-01 tests (docs/meal-planner/import-agent.md).
"""
import json
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
OLLAMA = "http://192.168.0.178:11434/api/chat"
FIELDS = ("quantity", "unit", "food", "note", "substitutes")

BASE = {"model": "qwen3.5:4b", "temperature": 0, "prompt": "parse-recipe-ingredients-neutral"}


def item_schema():
    return {"type": "object", "additionalProperties": False, "required": list(FIELDS), "properties": {
        "quantity": {"type": ["number", "null"]}, "unit": {"type": ["string", "null"]},
        "food": {"type": ["string", "null"]}, "note": {"type": ["string", "null"]},
        "substitutes": {"type": "array", "items": {"type": "string"}}}}


def keyed_schema(n):
    """One required key per input line, so the reply cannot hold more or fewer items."""
    keys = [str(i) for i in range(1, n + 1)]
    return {"type": "object", "additionalProperties": False, "required": keys,
            "properties": {k: item_schema() for k in keys}}


def ask(cfg, lines):
    """One model call. Returns (items in input order or None, raw record)."""
    system = (HERE / "prompts" / f"{cfg['prompt']}.txt").read_text(encoding="utf-8")
    user = "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1))
    body = {"model": cfg["model"], "stream": False, "think": False, "format": keyed_schema(len(lines)),
            "options": {"temperature": cfg["temperature"], "num_ctx": 8192, "num_predict": 4000},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": "Numbered ingredient lines. Return one entry per number.\n" + user}]}
    if cfg["model"].startswith(("gemma", "llama", "qwen2")):
        body.pop("think")  # these models do not support the thinking switch
    t = time.time()
    r = requests.post(OLLAMA, json=body, timeout=900)
    r.raise_for_status()
    reply = r.json()
    raw = {"request": body, "reply": reply, "seconds": round(time.time() - t, 1)}
    try:
        data = json.loads(reply["message"]["content"])
        items = [data[str(i)] for i in range(1, len(lines) + 1)]
        extra = set(data) - {str(i) for i in range(1, len(lines) + 1)}
        raw["count_error"] = f"extra keys {sorted(extra)}" if extra else None
        if extra:
            items = None
    except (ValueError, KeyError, TypeError) as e:
        items, raw["count_error"] = None, f"{type(e).__name__}: {e}"
    return items, raw


def to_score(items):
    """Model items -> the shape score.parse expects (unit and food as lists of names)."""
    return [{"quantity": x.get("quantity"), "note": x.get("note"), "unit": [x.get("unit") or ""],
             "food": [x.get("food") or ""], "substitutes": x.get("substitutes") or []} for x in items]


def full_rows(items, gold):
    """Lines with every check right: the primary measure."""
    import score  # tests only: the import process does not need it
    bad = {int(i.split(":")[0].split()[1]) for i in score.parse(to_score(items), gold)[2] if i.startswith("row ")}
    return len(gold["parsed"]) - len(bad)


def fixture_lines(recipe):
    gold = json.loads((HERE / "fixtures" / f"{recipe}.json").read_text(encoding="utf-8"))
    return [" ".join(i["text"].split()) for i in gold["ingredients"]]

