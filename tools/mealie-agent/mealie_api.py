"""Small Mealie API client, used by import_recipe.py and writeback.py, with a small CLI.

Needs MEALIE_URL (default http://127.0.0.1:9000, through the SSH tunnel) and
MEALIE_TOKEN, from the environment or the repo's .env. The token is never printed.

Guard rail: delete only accepts recipes this tool imported (listed in runs/created.json).

    python tools/mealie-agent/mealie_api.py get SLUG
    python tools/mealie-agent/mealie_api.py delete SLUG
"""
import argparse
import json
import os
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
CREATED = RUNS / "created.json"


def load_env():
    path = HERE.parent.parent / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() in ("MEALIE_URL", "MEALIE_TOKEN"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def save(path, data):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


class Mealie:
    def __init__(self):
        load_env()
        self.url = os.environ.get("MEALIE_URL", "http://127.0.0.1:9000").rstrip("/")
        token = os.environ.get("MEALIE_TOKEN")
        if not token:
            raise SystemExit("MEALIE_TOKEN is not set (see docs/meal-planner/import-agent.md)")
        self.http = requests.Session()
        self.http.headers.update({"Authorization": f"Bearer {token}", "Accept-Language": "fr-CA"})

    def call(self, method, path, timeout=60, **kw):
        r = self.http.request(method, self.url + path, timeout=timeout, **kw)
        if not r.ok:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.content else None

    def created(self):
        return json.loads(CREATED.read_text(encoding="utf-8")) if CREATED.exists() else {}

    def get(self, slug):
        return self.call("GET", f"/api/recipes/{slug}")

    def delete(self, slug):
        recipe = self.get(slug)
        if recipe["id"] not in self.created():
            raise SystemExit(f"refused: {slug} was not created by this tool")
        self.call("DELETE", f"/api/recipes/{slug}")
        left = self.created()
        left.pop(recipe["id"])
        save(CREATED, left)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("get").add_argument("slug")
    sub.add_parser("delete").add_argument("slug")
    a = ap.parse_args()
    m = Mealie()
    if a.cmd == "get":
        print(json.dumps(m.get(a.slug), ensure_ascii=False, indent=1))
    elif a.cmd == "delete":
        m.delete(a.slug)


if __name__ == "__main__":
    main()
