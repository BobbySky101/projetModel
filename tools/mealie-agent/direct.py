"""Parse a recipe's ingredient lines with the local model directly (not through Mealie), and score.

    python tools/mealie-agent/direct.py run CONFIG RECIPE [RUN]     # one config on one recipe
    python tools/mealie-agent/direct.py probe RECIPE N              # keyed-schema count check

Lines come from fixtures/<recipe>.json (the same lines as Mealie's AI-off import). CONFIGS below
says what each config changes. Raw requests and replies go to runs/direct/.
"""
import json
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
OUT = HERE / "runs" / "direct"
OLLAMA = "http://192.168.0.178:11434/api/chat"
FIELDS = ("quantity", "unit", "food", "note", "substitutes")

BASE = {"model": "qwen3.5:4b", "temperature": 0, "prompt": "parse-recipe-ingredients-neutral", "mode": "keyed"}
CONFIGS = {
    "A": {},
    "B": {"temperature": 0.2},
    "C": {"temperature": 1},
    "D": {"prompt": "parse-short"},
    "E": {"mode": "line"},
    "F": {"model": "llama3.2:latest"},
    "G": {"model": "gemma3:4b"},
    "H": {"model": "qwen2.5:7b"},
    "R": {"model": "none", "mode": "regex", "prompt": None, "temperature": None},  # baseline 0, regex_parse.py
}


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


def parse(cfg, lines):
    """All lines in one call, or one call per line. Returns (items or None, raw records)."""
    if cfg["mode"] == "regex":
        import regex_parse
        t = time.time()
        return [regex_parse.parse_line(x) for x in lines], [{"seconds": round(time.time() - t, 3), "count_error": None}]
    if cfg["mode"] == "line":
        items, raws = [], []
        for x in lines:
            got, raw = ask(cfg, [x])
            raws.append(raw)
            if got is None:
                return None, raws
            items += got
        return items, raws
    items, raw = ask(cfg, lines)
    return items, [raw]


def to_score(items):
    """Model items -> the shape score.parse expects (unit and food as lists of names)."""
    return [{"quantity": x.get("quantity"), "note": x.get("note"), "unit": [x.get("unit") or ""],
             "food": [x.get("food") or ""], "substitutes": x.get("substitutes") or []} for x in items]


def full_rows(items, gold):
    """Lines with every check right: the primary measure."""
    import score  # test commands only: the import process does not need it
    bad = {int(i.split(":")[0].split()[1]) for i in score.parse(to_score(items), gold)[2] if i.startswith("row ")}
    return len(gold["parsed"]) - len(bad)


def fixture_lines(recipe):
    gold = json.loads((HERE / "fixtures" / f"{recipe}.json").read_text(encoding="utf-8"))
    return [" ".join(i["text"].split()) for i in gold["ingredients"]]


def run(name, recipe, run_no="1"):
    cfg = {**BASE, **CONFIGS[name]}
    import score
    gold = json.loads((HERE / "fixtures" / f"{recipe}.json").read_text(encoding="utf-8"))
    lines = fixture_lines(recipe)
    items, raws = parse(cfg, lines)
    seconds = sum(r["seconds"] for r in raws)
    pts = score.parse(to_score(items), gold) if items else (0, 1, ["no result: " + str(raws[-1]["count_error"])])
    full = full_rows(items, gold) if items else 0
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}-{recipe}-{run_no}.json").write_text(json.dumps(
        {"config": cfg, "lines": lines, "items": items, "score": pts, "full": full, "raws": raws},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name} {recipe} run {run_no}: full lines {full}/{len(lines)}, points {pts[0]}/{pts[1]}, "
          f"{seconds:.0f}s, calls {len(raws)}", flush=True)
    for i in pts[2]:
        print("   ", i[:150], flush=True)
    return full, pts, seconds


def probe(recipe, n):
    cfg = {**BASE, "temperature": 1}  # randomness on purpose: does the schema still hold the count?
    lines = fixture_lines(recipe)
    for k in range(int(n)):
        items, raws = parse(cfg, lines)
        print(f"probe {recipe} {k + 1}: {'21 of 21 keys' if items else raws[0]['count_error']}, "
              f"{raws[0]['seconds']}s, done_reason {raws[0]['reply'].get('done_reason')}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    {"run": run, "probe": probe}[sys.argv[1]](*sys.argv[2:])
