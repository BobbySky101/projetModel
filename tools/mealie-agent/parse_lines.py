"""Parse a recipe's ingredient lines through Mealie, one request per line or all in one, and score.

    python tools/mealie-agent/parse_lines.py import chili cipate
    python tools/mealie-agent/parse_lines.py parse RECIPE line|list RUN

Nothing is saved to the recipe. Imported recipes are kept. Results: runs/perline/.
"""
import json
import sys
import time

import loop
import score
from mealie_api import CREATED, RUNS, Mealie, save

OUT = RUNS / "perline"


def do_import(names):
    m = Mealie()
    for name in names:
        gold = loop.json.loads((loop.HERE / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))
        slug = m.call("POST", "/api/recipes/create/url", timeout=300,
                      json={"url": gold["url"], "includeTags": False, "includeCategories": False})
        r = m.get(slug)
        save(CREATED, {**m.created(), r["id"]: slug})
        lines = [i["note"] for i in r["recipeIngredient"]]
        save(OUT / f"{name}-lines.json", lines)
        b = score.build(loop.to_build(r), gold)
        print(f"{name}: kept as {slug} | {len(lines)}/{len(gold['ingredients'])} ingredients, "
              f"{len(r['recipeInstructions'])}/{len(gold['instructions'])} steps, build {b[0]}/{b[1]}")
        for n, x in enumerate(lines, 1):
            print(f"  {n:2} {x}")


def do_parse(name, mode, run):
    m = Mealie()
    gold = json.loads((loop.HERE / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))
    lines = json.loads((OUT / f"{name}-lines.json").read_text(encoding="utf-8"))
    rows, errors, times = [], [], []
    for n, part in enumerate([[x] for x in lines] if mode == "line" else [lines], 1):
        t = time.time()
        try:
            got = m.parse(part)
            if len(got) != len(part):
                raise RuntimeError(f"{len(got)} results for {len(part)} lines")
        except Exception as e:
            if isinstance(e, OSError):
                raise  # network loss, not a model result
            errors.append(f"request {n}: {str(e)[:120]}")
            got = [None] * len(part)
        times.append(time.time() - t)
        rows += got
    empty = {"ingredient": {}}
    items = loop.to_parse([r or empty for r in rows]) if any(rows) else None
    s = score.parse(items, gold)
    save(OUT / f"{name}-{mode}-{run}.json", {"rows": rows, "errors": errors, "seconds": times, "score": s})
    print(f"{name} {mode} run {run}: parse {s[0]}/{s[1]}, failed requests {len(errors)}/{len(times)}, "
          f"total {sum(times):.0f}s, per request {sum(times) / len(times):.1f}s", *errors, sep="\n  ", flush=True)
    for i in s[2] if items else []:
        print("  ", i[:140], flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "import":
        do_import(sys.argv[2:])
    else:
        do_parse(*sys.argv[2:5])
