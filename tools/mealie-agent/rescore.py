"""Rescore every saved run with the current scorer and print means per label.

    python tools/mealie-agent/rescore.py
"""
import json
import sys
from collections import defaultdict

import loop
import score


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    groups = defaultdict(list)
    for f in sorted(loop.RUNS.glob("2*/score.json")):
        row = json.loads(f.read_text(encoding="utf-8"))
        gold = json.loads((loop.HERE / "fixtures" / f"{row['recipe']}.json").read_text(encoding="utf-8"))
        data = {n: json.loads(p.read_text(encoding="utf-8")) if (p := f.parent / f"{n}.json").exists() else None
                for n in ("recipe", "parsed")}
        r, p = data["recipe"], data["parsed"]
        res = (score.build(loop.to_build(r) if r else None, gold),
               score.enrich(loop.to_enrich(r) if r else None, gold),
               score.parse(loop.to_parse(p) if p else None, gold))
        groups[row["label"], row["recipe"]].append(res)
    for (label, recipe), runs in groups.items():
        cells = []
        for i, step in enumerate(loop.STEPS):
            got = [r[i][0] for r in runs]
            cells.append(f"{step} {sum(got) / len(got):.1f}/{runs[0][i][1]} {got}")
        print(f"{label} | {recipe} | " + " | ".join(cells))


if __name__ == "__main__":
    main()
