"""Show, for each saved run whose label starts with a text, what Mealie sent and got back.

Equal request and response hashes between runs mean the model was repeatable.

    python tools/mealie-agent/inspect_runs.py "row 2"
"""
import hashlib
import json
import sys

from mealie_api import RUNS


def short(text):
    return hashlib.md5(text.encode()).hexdigest()[:6]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for f in sorted(RUNS.glob("2*/score.json")):
        row = json.loads(f.read_text(encoding="utf-8"))
        if not row["label"].startswith(sys.argv[1]):
            continue
        settings = json.loads((f.parent / "settings.json").read_text(encoding="utf-8"))
        custom = [p["name"] for p in settings["prompts"]["prompts"] if p["mode"]]
        print(f.parent.name, row["model"], "overrides:", custom or "none")
        for e in json.loads((f.parent / "traffic.json").read_text(encoding="utf-8")):
            q, r = json.loads(e["request"]), json.loads(e["response"])
            c = r["choices"][0]
            print("  ", q["messages"][0]["content"][:24].replace("\n", " "), "| model", q["model"],
                  "| thinking", q.get("reasoning_effort"), "| req", short(json.dumps(q["messages"])),
                  "resp", short(c["message"]["content"]), r["usage"]["completion_tokens"], c["finish_reason"])


if __name__ == "__main__":
    main()
