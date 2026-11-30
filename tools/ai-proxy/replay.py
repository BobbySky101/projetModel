"""Replay the last chat request from traffic.jsonl with three variants.

Variants: as-is, reasoning off (Qwen), and llama3.2. Each reply is saved to
~/ai-proxy/out-<variant>.json and a summary is printed.

Run on the server:
    python3 ~/ai-proxy/replay.py
"""
import json, urllib.request

LOG = "/home/maddodvapeur/ai-proxy/traffic.jsonl"
URL = "http://127.0.0.1:11434/v1/chat/completions"

entries = [json.loads(l) for l in open(LOG, encoding="utf-8")]
last = [e for e in entries if e["path"].startswith("/v1/chat/completions")][-1]
base = json.loads(last["request"])
base["stream"] = False

variants = {
    "as-is": {},
    "no-reasoning": {"reasoning_effort": "none"},
    "llama3.2": {"model": "llama3.2:latest"},
}
for name, extra in variants.items():
    body = dict(base, **extra)
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=900))
    m = r["choices"][0]["message"]
    content = m.get("content") or ""
    with open(f"/home/maddodvapeur/ai-proxy/out-{name}.json", "w", encoding="utf-8") as f:
        f.write(content)
    print(f"== {name}")
    print("  tokens:", r["usage"]["completion_tokens"], "| finish:", r["choices"][0]["finish_reason"])
    print("  content chars:", len(content), "| reasoning chars:", len(m.get("reasoning") or ""))
