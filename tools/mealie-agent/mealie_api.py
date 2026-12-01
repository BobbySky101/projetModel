"""Small Mealie API client and CLI for the recipe-import loop.

Needs MEALIE_URL (default http://127.0.0.1:9000, through the SSH tunnel) and
MEALIE_TOKEN, from the environment or the repo's .env. The token is never printed.

Guard rails:
  - every prompt or settings write first saves the current state to runs/backup-*.json
  - delete only accepts recipes this tool imported (listed in runs/created.json)
  - use-model only changes the model of the existing provider PROVIDER_NAME, never its URL

    python tools/mealie-agent/mealie_api.py status
    python tools/mealie-agent/mealie_api.py pull-prompts
    python tools/mealie-agent/mealie_api.py push-prompt recipes.build-recipe FILE
    python tools/mealie-agent/mealie_api.py reset-prompt recipes.build-recipe
    python tools/mealie-agent/mealie_api.py use-model MODEL
    python tools/mealie-agent/mealie_api.py restore runs/backup-XXXX.json
    python tools/mealie-agent/mealie_api.py import-ai URL
    python tools/mealie-agent/mealie_api.py get SLUG
    python tools/mealie-agent/mealie_api.py delete SLUG
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
CREATED = RUNS / "created.json"
PROVIDER_NAME = "Ollama"
PROVIDERS = "/api/groups/ai-providers"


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

    # --- settings and prompts

    def snapshot(self):
        settings = self.call("GET", f"{PROVIDERS}/settings")
        settings["providers"] = [self.call("GET", f"{PROVIDERS}/providers/{p['id']}")
                                 for p in settings["providers"]]
        return {"version": self.call("GET", "/api/app/about").get("version"),
                "settings": settings,
                "prompts": self.call("GET", f"{PROVIDERS}/prompts")}

    def backup(self):
        snap = self.snapshot()
        path = RUNS / f"backup-{time.strftime('%Y%m%d-%H%M%S')}.json"
        save(path, snap)
        print("backup:", path)
        return snap

    def push_prompt(self, name, content):
        self.backup()
        self.call("PUT", f"{PROVIDERS}/prompts/{name}", json={"mode": "override", "content": content})

    def reset_prompt(self, name):
        self.backup()
        self.call("DELETE", f"{PROVIDERS}/prompts/{name}")

    def _set_default(self, settings, provider_id):
        self.call("PUT", f"{PROVIDERS}/settings", json={
            "defaultProviderId": provider_id,
            "audioProviderId": settings["audioProviderId"],
            "imageProviderId": settings["imageProviderId"],
            "enrichNonAiImports": settings.get("enrichNonAiImports", False)})

    def use_model(self, model):
        """Set the model on the user's existing provider and make it the default.

        The base URL stays (the logging proxy), and Mealie keeps the stored API key
        because the URL does not change."""
        settings = self.backup()["settings"]
        p = next(x for x in settings["providers"] if x["name"] == PROVIDER_NAME)
        body = {k: p[k] for k in ("name", "baseUrl", "timeout", "requestHeaders", "requestParams")}
        self.call("PUT", f"{PROVIDERS}/providers/{p['id']}", json={**body, "model": model})
        self._set_default(settings, p["id"])

    def test_provider(self):
        p = next(x for x in self.snapshot()["settings"]["providers"] if x["name"] == PROVIDER_NAME)
        return self.call("POST", f"{PROVIDERS}/providers/{p['id']}/test", timeout=600)

    def restore(self, snap):
        """Put back prompts, provider settings and the default provider. Deleted
        providers are not recreated (Mealie never returns their API keys)."""
        self.backup()
        for p in snap["prompts"]["prompts"]:
            path = f"{PROVIDERS}/prompts/{p['name']}"
            if p["mode"]:
                self.call("PUT", path, json={"mode": p["mode"], "content": p["content"]})
            else:
                self.call("DELETE", path)
        for p in snap["settings"]["providers"]:
            body = {k: p[k] for k in ("name", "baseUrl", "timeout", "requestHeaders", "requestParams", "model")}
            self.call("PUT", f"{PROVIDERS}/providers/{p['id']}", json=body)
        self._set_default(snap["settings"], snap["settings"]["defaultProviderId"])

    # --- recipes

    def created(self):
        return json.loads(CREATED.read_text(encoding="utf-8")) if CREATED.exists() else {}

    def import_ai(self, url):
        # Multipart form, as documented for POST /api/recipes/create/ai.
        slug = self.call("POST", "/api/recipes/create/ai", timeout=1800,
                         files={"url": (None, url), "createNewOrganizers": (None, "false")})
        recipe = self.get(slug)
        save(CREATED, {**self.created(), recipe["id"]: slug})
        return recipe

    def get(self, slug):
        return self.call("GET", f"/api/recipes/{slug}")

    def parse(self, lines, parser="openai"):
        return self.call("POST", "/api/parser/ingredients", timeout=1800,
                         json={"parser": parser, "ingredients": lines})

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
    sub.add_parser("status")
    sub.add_parser("pull-prompts")
    sub.add_parser("test")
    p = sub.add_parser("push-prompt")
    p.add_argument("name")
    p.add_argument("file", type=Path)
    sub.add_parser("reset-prompt").add_argument("name")
    p = sub.add_parser("use-model")
    p.add_argument("model")
    sub.add_parser("restore").add_argument("file", type=Path)
    sub.add_parser("import-ai").add_argument("url")
    sub.add_parser("get").add_argument("slug")
    sub.add_parser("delete").add_argument("slug")
    a = ap.parse_args()
    m = Mealie()

    if a.cmd == "status":
        s = m.snapshot()
        default = s["settings"]["defaultProviderId"]
        print("Mealie", s["version"])
        for pr in s["settings"]["providers"]:
            print("*" if pr["id"] == default else " ", pr["name"], pr["model"], pr["baseUrl"])
        for pr in s["prompts"]["prompts"]:
            print(f"  {pr['name']}: {pr['mode'] or 'default'}"
                  + (" (built-in changed since)" if pr["defaultChanged"] else ""))
    elif a.cmd == "test":
        print(m.test_provider())
    elif a.cmd == "pull-prompts":
        m.backup()
    elif a.cmd == "push-prompt":
        m.push_prompt(a.name, a.file.read_text(encoding="utf-8"))
    elif a.cmd == "reset-prompt":
        m.reset_prompt(a.name)
    elif a.cmd == "use-model":
        m.use_model(a.model)
    elif a.cmd == "restore":
        m.restore(json.loads(a.file.read_text(encoding="utf-8")))
    elif a.cmd == "import-ai":
        print(json.dumps(m.import_ai(a.url), ensure_ascii=False, indent=1))
    elif a.cmd == "get":
        print(json.dumps(m.get(a.slug), ensure_ascii=False, indent=1))
    elif a.cmd == "delete":
        m.delete(a.slug)


if __name__ == "__main__":
    main()
