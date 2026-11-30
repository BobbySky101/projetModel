"""Logging proxy between Mealie and Ollama.

Listens on 127.0.0.1:11435, writes every request and response to traffic.jsonl,
and forwards to Ollama on 127.0.0.1:11434. For Qwen models it adds
reasoning_effort="none" to chat requests so the answer is not spent on thinking.

Run on the server:
    nohup python3 ~/ai-proxy/proxy.py > ~/ai-proxy/proxy.out 2>&1 &
Stop:
    pkill -f ~/ai-proxy/proxy.py
"""
import http.server, json, time, urllib.request, urllib.error

UPSTREAM = "http://127.0.0.1:11434"
LOG = "/home/maddodvapeur/ai-proxy/traffic.jsonl"


class Handler(http.server.BaseHTTPRequestHandler):
    def _forward(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""

        # Turn off Qwen's thinking mode for chat requests.
        if self.command == "POST" and "/chat/completions" in self.path and body:
            data = json.loads(body)
            if str(data.get("model", "")).startswith("qwen"):
                data["reasoning_effort"] = "none"
                body = json.dumps(data).encode("utf-8")

        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ("host", "content-length", "accept-encoding")}
        req = urllib.request.Request(UPSTREAM + self.path, data=body or None,
                                     method=self.command, headers=headers)
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "method": self.command,
                 "path": self.path, "request": body.decode("utf-8", "replace")}
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                status, data = r.status, r.read()
                ctype = r.headers.get("Content-Type", "application/json")
        except urllib.error.HTTPError as e:
            status, data = e.code, e.read()
            ctype = "application/json"
        entry["status"] = status
        entry["response"] = data.decode("utf-8", "replace")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = _forward
    do_POST = _forward

    def log_message(self, *args):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", 11435), Handler).serve_forever()
