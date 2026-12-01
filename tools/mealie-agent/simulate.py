"""Reproduce the requests Mealie v3.31.0 sends during "Import with AI", against Ollama.

Lets prompts and models be tuned without Mealie. Same steps, message layout and
response schemas as Mealie's import workflow; temperature etc. come from the
model, because Mealie never sends them. Simulated results are NOT Mealie results:
confirm with loop.py before calling something verified.

    python tools/mealie-agent/simulate.py MODEL [--runs 3] [--prompts DIR] [--no-think]

--no-think sends reasoning_effort=none, as tools/ai-proxy/proxy.py does.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

import score

HERE = Path(__file__).resolve().parent
S = {"type": "string"}
I = {"type": "integer"}


def opt(schema, description=None):
    out = {"anyOf": [schema, {"type": "null"}]}
    return {**out, "description": description} if description else out


def arr(schema, description=None):
    out = {"type": "array", "items": schema}
    return {**out, "description": description} if description else out


def obj(**props):
    # OpenAI strict mode: every property required, nothing extra.
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


NUTRITION = obj(**{k: opt(S) for k in (
    "calories", "carbohydrate_content", "cholesterol_content", "fat_content", "fiber_content",
    "protein_content", "saturated_fat_content", "sodium_content", "sugar_content",
    "trans_fat_content", "unsaturated_fat_content")})
TIME = "time as an ISO 8601 duration, e.g., 'PT1H30M', or plain text if it isn't a clear duration. "

# Field names, order and constraints follow mealie/schema/openai/*.py at v3.31.0.
SCHEMAS = {
    "build-recipe": obj(
        name=S, description=opt(S), recipe_yield=opt(S, "Recipe yield, e.g., '12 cookies' or '4 servings'."),
        total_time=opt(S, "Total " + TIME + "Use if only one time is available."),
        prep_time=opt(S, "Prep " + TIME + "Do not duplicate total_time."),
        perform_time=opt(S, "Cook/perform " + TIME + "Do not duplicate total_time."),
        ingredients=arr(obj(title=opt(S, "Ingredient section title. Only set on the first item in each section."),
                            text=S), "List of ingredients in order."),
        instructions=arr(obj(title=opt(S, "Instruction section title. Only set on the first step in each section."),
                             text=S), "List of instruction steps in order."),
        notes=arr(obj(title=opt(S), text=S), "List of notes, tips, or variations."),
        nutrition=opt(NUTRITION, "Only if the source provides it.")),
    "enrich-instructions": obj(instructions=arr(obj(
        step=I, ingredients=arr(I), notes=arr(I), duration=opt(S, "ISO 8601 duration, e.g., 'PT25M'."),
        summary=opt(S), text=opt(S)))),
    "parse-recipe-ingredients": obj(ingredients=arr(obj(
        quantity=opt({"type": "number"}), unit=opt(S), food=opt(S), note=opt(S), substitutes=arr(S)))),
}


def ask(a, step, message):
    prompt = (a.prompts / f"{step}.txt").read_text(encoding="utf-8")
    body = {"model": a.model, "messages": [{"role": "system", "content": prompt},
                                           {"role": "user", "content": [{"type": "text", "text": message}]}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": step, "strict": True, "schema": SCHEMAS[step]}}}
    if a.no_think:
        body["reasoning_effort"] = "none"
    t = time.time()
    r = requests.post(a.host + "/v1/chat/completions", json=body, timeout=900)
    if not r.ok:
        raise RuntimeError(r.text[:300])
    d = r.json()
    c = d["choices"][0]
    print(f"  {step}: {time.time() - t:.0f}s in={d['usage']['prompt_tokens']} out={d['usage']['completion_tokens']}"
          f" finish={c['finish_reason']} reasoning={len(c['message'].get('reasoning') or '')}")
    if c["finish_reason"] == "length":
        raise RuntimeError("LengthFinishReasonError (Mealie would fail here)")
    return json.loads(c["message"]["content"])


def page_text(path):
    """Same text Mealie's StructuredDataCompiler builds: page text then raw JSON-LD."""
    import bs4
    soup = bs4.BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    ld = "\n\n".join(str(s.string) for s in soup.find_all("script", type="application/ld+json") if s.string)
    return (soup.get_text(separator="\n", strip=True) + ld).strip()


def one_line(s):
    return " ".join(s.split())


def enrich_message(recipe):
    def section(head, lines):
        return [head + ":\n" + "\n".join(lines)] if lines else []
    ingredients = []
    for n, i in enumerate(recipe["ingredients"], 1):
        if i["title"]:
            ingredients.append(f"[{one_line(i['title'])}]")
        ingredients.append(f"{n}. {one_line(i['text'])}")
    notes = [f"{n}. " + one_line(f"{x['title']}: {x['text']}" if x["title"] else x["text"])
             for n, x in enumerate(recipe["notes"], 1)]
    steps = [f"{n}. {one_line(x['text'])}" for n, x in enumerate(recipe["instructions"], 1)]
    return "\n\n".join(section("Ingredients", ingredients) + section("Notes", notes)
                       + section("Instruction steps", steps))


def run(a, gold):
    recipe = enrich = parsed = None
    try:
        recipe = ask(a, "build-recipe", "Below is the transcribed recipe source.\n\n" + page_text(a.page))
        for key in ("ingredients", "instructions", "notes"):
            recipe[key] = [x for x in recipe[key] if x["text"]]
    except Exception as e:
        print("  build FAILED", str(e)[:200])
    # Later steps run on the gold recipe too, so one bad step does not hide the others.
    base = {"ingredients": gold["ingredients"], "instructions": gold["instructions"], "notes": gold["notes"]}
    try:
        enrich = ask(a, "enrich-instructions", enrich_message(base))["instructions"]
    except Exception as e:
        print("  enrich FAILED", str(e)[:200])
    try:
        lines = [i["text"] for i in gold["ingredients"]]
        parsed = ask(a, "parse-recipe-ingredients",
                     json.dumps(lines, separators=(",", ":")))["ingredients"]
    except Exception as e:
        print("  parse FAILED", str(e)[:200])
    return recipe, enrich, parsed


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--prompts", type=Path, default=HERE / "prompts")
    ap.add_argument("--page", type=Path, required=True, help="saved HTML of the recipe page")
    ap.add_argument("--gold", type=Path, default=HERE / "fixtures" / "chili.json")
    ap.add_argument("--host", default=os.environ.get("OLLAMA_URL", "http://192.168.0.178:11434"))
    ap.add_argument("--no-think", action="store_true")
    ap.add_argument("--dump", type=Path)
    a = ap.parse_args()
    gold = json.loads(a.gold.read_text(encoding="utf-8"))
    for n in range(1, a.runs + 1):
        print(f"== {a.model} prompts={a.prompts.name} run {n}")
        recipe, enrich, parsed = run(a, gold)
        for name, (got, total, issues) in (("build", score.build(recipe, gold)),
                                           ("enrich", score.enrich(enrich, gold)),
                                           ("parse", score.parse(parsed, gold))):
            print(f"  {name}: {got}/{total}")
            for x in issues[:12]:
                print("     -", x[:170])
        if a.dump:
            a.dump.write_text(json.dumps([recipe, enrich, parsed], ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
