"""Metro prices for an ingredient list, read from metro.ca search pages.

Metro blocks plain HTTP clients and automated browsers (HTTP 403), so pages are
loaded in your own Chrome, with your session and store. The small extension in
tools/flyer/chrome-extension/ (load it once, see docs/meal-planner/metro-prices.md)
sends the product tiles of each search page back to this script, then closes the tab.

    python tools/flyer/metro_prices.py collect      # Chrome open: search each term, write a dated CSV
    python tools/flyer/metro_prices.py collect --mealie --limit 10 --max-terms 60 --flyer-pages 5
    python tools/flyer/metro_prices.py collect --dry-run

Terms come from tools/flyer/ingredients.txt (one per line, # for comments) and,
with --mealie, from Mealie's food list. Each run first reads the first --flyer-pages
pages of Metro's flyer listing (term 'circulaire', every item kept). Output: tools/flyer/data/metro-prices-DATE.csv

The run opens one tab at a time, 5-10 s apart, is capped by --max-terms, and stops
at the first sign of blocking (challenge page, missing store, no page received).
Metro's terms on automated reading are unclear: keep runs small and start them yourself.
"""
import argparse
import csv
import hmac
import json
import os
import queue
import random
import re
import secrets
import subprocess
import sys
import threading
import time
import unicodedata
import webbrowser
from datetime import date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
TERMS_FILE = HERE / "ingredients.txt"
BASE = "https://www.metro.ca"
SEARCH_URL = BASE + "/epicerie-en-ligne/recherche?filter={}"
# Flyer listing ("Circulaire et spéciaux"): page 1 is /circulaire, then /circulaire-page-2 ...
FLYER_URL = BASE + "/epicerie-en-ligne/circulaire{}?sortOrder=relevance&filter=" + quote(":relevance:deal:Circulaire et promotions")
FLYER_TERM = "circulaire"
SKIP_CATEGORIES = {"PL01"}  # delivery pass: shown first on every search
DELAY = (5, 10)
PAGE_TIMEOUT = 45  # seconds to wait for the extension to send a page
MAX_BODY = 10_000_000
MARKER = "metro-prices"  # URL fragment the extension looks for; never sent to Metro
BLOCK_WORDS = ("captcha", "access denied", "pardon our interruption", "accès refusé", "request unsuccessful")

COLUMNS = [
    "date", "store", "term", "page", "rank", "product_code", "name", "brand", "category", "size",
    "price", "regular_price", "sale_price", "member_price", "unit_price", "unit_basis", "regular_unit_price",
    "approx", "promo_type", "is_weighted", "url", "warnings",
]

PRICE_RE = re.compile(r"(\d+(?:[  ]\d{3})*,\d{2})\s*\$")
UNIT_RE = re.compile(r"(\d+(?:[  ]\d{3})*,\d{2})\s*\$\s*/\s*([0-9]*\s*[a-zA-Z.]+)")


class Stop(Exception):
    """Stop the whole run: Metro may be blocking us, or the page is not what we expect."""


# --- parsing (pure, tested offline)

def _text(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def to_decimal(text):
    """'5,99' or '1 299,00' -> Decimal. None when there is no price."""
    m = PRICE_RE.search(text or "")
    if not m:
        return None
    return Decimal(m.group(1).replace(" ", "").replace(" ", "").replace(",", "."))


def unit_price(el):
    """First '1,76 $ /100g' or '6,59 $ /kg' in a secondary-price element -> (Decimal, basis)."""
    m = UNIT_RE.search(_text(el))
    if not m:
        return None, ""
    basis = re.sub(r"\s+", "", m.group(2)).rstrip(".")
    return Decimal(m.group(1).replace(" ", "").replace(" ", "").replace(",", ".")), basis


def _has(el, cls):
    return cls in (el.get("class") or [])


def store_name(soup):
    return _text(soup.select_one(".cartStoreInfo"))


def parse_tile(tile):
    """One .default-product-tile -> row dict (without date, store, term, rank)."""
    warnings = []
    sale_els = tile.select(".pricing__sale-price")
    second_els = tile.select(".pricing__secondary-price")
    member_el = next((e for e in sale_els if _has(e, "member-price")), None)
    promo_el = next((e for e in sale_els if _has(e, "promo-price")), None)
    plain_el = next((e for e in sale_els if not _has(e, "member-price") and not _has(e, "promo-price")), None)
    shelf_el = promo_el or plain_el

    price = to_decimal(_text(shelf_el))
    member = to_decimal(_text(member_el))
    before_el = tile.select_one(".pricing__before-price")
    before = to_decimal(_text(before_el))
    regular_unit = None
    if before is not None and re.search(r"\$\s*/", _text(before_el)):
        # Weighted items show the regular price per kg/lb, not per item: never compare it to the item price.
        regular_unit, regular_basis = unit_price(before_el)
        before = None
        warnings.append(f"regular price only per {regular_basis}")
    if price is None:
        warnings.append("no shelf price")

    # unit price that goes with the shelf price (not the member price)
    if promo_el is not None:
        unit_el = next((e for e in second_els if _has(e, "promo-price")), None)
    else:
        unit_el = next((e for e in second_els if not _has(e, "member-price")), None)
    unit, basis = unit_price(unit_el)
    if unit_el is not None and unit is None:
        warnings.append("unit price not read")

    if promo_el is not None and before is None and regular_unit is None:
        warnings.append("sale without a regular price")
    if regular_unit is not None and basis and regular_basis != basis:
        warnings.append(f"regular unit price per {regular_basis}, sale per {basis}")
    if before is not None and price is not None and price > before:
        warnings.append("sale price above regular price")
    if member is not None and price is not None and member > price:
        warnings.append("member price above shelf price")

    link = next((a.get("href", "") for a in tile.select("a[href]") if "/p/" in a.get("href", "")), "")
    link = link.split("?")[0].split("#")[0]
    name = _text(tile.select_one(".head__title")) or tile.get("data-product-name", "")

    return {
        "product_code": tile.get("data-product-code", ""),
        "name": name,
        "brand": tile.get("data-product-brand", ""),
        "category": tile.get("data-product-category", ""),
        "size": _text(tile.select_one(".head__unit-details")),
        "price": price,
        "regular_price": before if before is not None else (None if regular_unit is not None else price),
        "sale_price": price if promo_el is not None else None,
        "member_price": member,
        "unit_price": unit,
        "unit_basis": basis,
        "regular_unit_price": regular_unit,
        "approx": "yes" if "env." in _text(shelf_el) else "",
        "promo_type": tile.get("data-promotion-type", ""),
        "is_weighted": tile.get("data-is-weighted", ""),
        "url": (BASE + link) if link.startswith("/") else link,
        "warnings": "; ".join(warnings),
    }


def parse_page(html, limit):
    """Search page HTML -> (store, rows, skipped). rows keep Metro's order."""
    soup = BeautifulSoup(html, "html.parser")
    rows, skipped = [], 0
    for tile in soup.select(".default-product-tile"):
        if tile.get("data-product-category-id") in SKIP_CATEGORIES:
            skipped += 1
            continue
        if limit is not None and len(rows) >= limit:
            break
        rows.append(parse_tile(tile))
    return store_name(soup), rows, skipped


# --- terms

def norm(term):
    t = unicodedata.normalize("NFKD", term.casefold())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def read_terms(path):
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


def mealie_terms():
    """Food names from Mealie (GET /api/foods). Needs the tunnel and MEALIE_TOKEN."""
    sys.path.insert(0, str(HERE.parent / "mealie-agent"))
    from mealie_api import Mealie

    m, names, page = Mealie(), [], 1
    while True:
        data = m.call("GET", f"/api/foods?page={page}&perPage=200")
        names += [f["name"] for f in data.get("items", []) if f.get("name")]
        if page >= data.get("total_pages", 1):
            return names
        page += 1


def merge_terms(*lists):
    seen, out = set(), []
    for lst in lists:
        for t in lst:
            k = norm(t)
            if k and k not in seen:
                seen.add(k)
                out.append(t.strip())
    return out


# --- listener: receives pages from the Chrome extension

class _Handler(BaseHTTPRequestHandler):
    def _reply(self, code):
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_OPTIONS(self):  # noqa: N802 (http.server naming)
        self._reply(204)

    def do_POST(self):  # noqa: N802
        if self.path != "/page":
            return self._reply(404)
        size = int(self.headers.get("Content-Length") or 0)
        if size <= 0 or size > MAX_BODY:
            return self._reply(413)
        try:
            msg = json.loads(self.rfile.read(size).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._reply(400)
        if not isinstance(msg, dict) or not hmac.compare_digest(str(msg.get("token", "")), self.server.token):
            return self._reply(403)
        self.server.inbox.put(msg)
        self._reply(204)

    def log_message(self, *_):
        pass


class Listener:
    """Local HTTP listener on 127.0.0.1 (random port). Only messages with the run's token are kept."""

    def __init__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.token = secrets.token_urlsafe(16)
        self.server.inbox = queue.Queue()
        self.port = self.server.server_address[1]
        self.token = self.server.token
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, page_url, page_id):
        return f"{page_url}#{MARKER}&port={self.port}&id={page_id}&token={self.token}"

    def wait(self, page_id, timeout=PAGE_TIMEOUT):
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return None
            try:
                msg = self.server.inbox.get(timeout=left)
            except queue.Empty:
                return None
            if str(msg.get("id")) == str(page_id):
                return msg

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def find_chrome():
    roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for root in filter(None, roots):
        exe = Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if exe.exists():
            return exe
    return None


def open_tab(url, chrome):
    """Open url as a new tab in the user's running Chrome (or the default browser)."""
    if chrome:
        subprocess.Popen([str(chrome), url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url, new=2)


def page_html(msg, term):
    """Extension message -> HTML, or raise Stop with the reason."""
    if msg is None:
        raise Stop(f"no page received for '{term}' within {PAGE_TIMEOUT} s "
                   "(is Chrome open with the 'Metro prices collector' extension loaded?)")
    if msg.get("status") == "ok" and msg.get("html"):
        return msg["html"]
    seen = (str(msg.get("title", "")) + " " + str(msg.get("text", ""))).casefold()
    for word in BLOCK_WORDS:
        if word in seen:
            raise Stop(f"challenge or block page ('{word}') for '{term}'")
    raise Stop(f"no product tiles on the page for '{term}' (layout change or block?)")


# --- the run (browser-independent, tested with a fake fetch)

def make_jobs(terms, limit, flyer_pages):
    """Pages to read, in order: the flyer listing (all tiles per page), then one search per term."""
    jobs = [{"term": FLYER_TERM, "page": n, "limit": None,
             "url": FLYER_URL.format("" if n == 1 else f"-page-{n}")} for n in range(1, flyer_pages + 1)]
    jobs += [{"term": t, "page": 1, "limit": limit, "url": SEARCH_URL.format(quote(t))} for t in terms]
    return jobs


def label(job):
    return f"{job['term']} p.{job['page']}" if job["term"] == FLYER_TERM else job["term"]


def collect(jobs, fetch_html, today, pause=lambda: time.sleep(random.uniform(*DELAY)), log=print):
    """fetch_html(index, job) -> HTML or raises Stop. Returns a summary dict."""
    out = {"rows": [], "empty": [], "warned": 0, "done": 0, "store": None, "stop": None}
    try:
        for i, job in enumerate(jobs):
            if i:
                pause()
            term = job["term"]
            page_store, found, _ = parse_page(fetch_html(i, job), job["limit"])
            if not page_store:
                raise Stop("no store name on the page: choose a store on metro.ca in your Chrome")
            if out["store"] is None:
                out["store"] = page_store
                log(f"Store: {page_store}")
            elif page_store != out["store"]:
                raise Stop(f"store changed from '{out['store']}' to '{page_store}'")
            out["done"] += 1
            if not found:
                out["empty"].append(label(job))
            for rank, r in enumerate(found, 1):
                out["warned"] += bool(r["warnings"])
                out["rows"].append({"date": today.isoformat(), "store": page_store, "term": term,
                                    "page": job["page"], "rank": rank, **r})
            log(f"[{i + 1}/{len(jobs)}] {label(job)}: {len(found)} products")
    except Stop as e:
        out["stop"] = str(e)
    except KeyboardInterrupt:
        out["stop"] = "interrupted (Ctrl+C)"
    return out


def output_path(today):
    DATA_DIR.mkdir(exist_ok=True)
    path = DATA_DIR / f"metro-prices-{today.isoformat()}.csv"
    if path.exists():
        path = DATA_DIR / f"metro-prices-{today.isoformat()}-{datetime.now():%H%M}.csv"
    return path


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if v is None else v) for k, v in r.items()})


def cmd_collect(args):
    terms = read_terms(args.terms)
    extra = []
    if args.mealie:
        extra = mealie_terms()
        print(f"Mealie: {len(extra)} food names")
    terms = merge_terms(terms, extra)
    if not terms and not args.flyer_pages:
        raise SystemExit(f"No terms. Add some to {args.terms}")
    if len(terms) > args.max_terms:
        print(f"{len(terms)} terms; only the first {args.max_terms} will be searched (--max-terms)")
        terms = terms[: args.max_terms]

    jobs = make_jobs(terms, args.limit, args.flyer_pages)
    if args.dry_run:
        for job in jobs:
            print(f"{label(job)}\t{job['url']}")
        print(f"{args.flyer_pages} flyer pages + {len(terms)} terms, no browser opened")
        return

    chrome = find_chrome()
    if not chrome:
        print("Chrome not found; using the default browser (the extension must be loaded there).")
    listener = Listener()
    print(f"Opening {len(jobs)} pages in Chrome ({args.flyer_pages} flyer pages, {len(terms)} searches), "
          "one at a time. Leave Chrome open; Ctrl+C stops.")

    def fetch_html(i, job):
        open_tab(listener.url(job["url"], i), chrome)
        return page_html(listener.wait(i), label(job))

    try:
        res = collect(jobs, fetch_html, date.today())
    finally:
        listener.close()

    rows = res["rows"]
    if rows:
        path = output_path(date.today())
        write_csv(path, rows)
        print(f"\nRead {res['done']} of {len(jobs)} pages; {len(rows)} rows -> {path}")
    else:
        print(f"\nRead {res['done']} of {len(jobs)} pages; no rows, no CSV written")
    if res["empty"]:
        print(f"No results: {', '.join(res['empty'])}")
    if res["warned"]:
        print(f"{res['warned']} rows have warnings (see the 'warnings' column)")
    if res["stop"]:
        print(f"STOPPED: {res['stop']}")
        sys.exit(2)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="search each term in your Chrome and write a CSV")
    c.add_argument("--terms", type=Path, default=TERMS_FILE)
    c.add_argument("--mealie", action="store_true", help="add Mealie's food names")
    c.add_argument("--limit", type=int, default=10, help="results kept per term (default 10)")
    c.add_argument("--max-terms", type=int, default=60, help="terms searched per run (default 60)")
    c.add_argument("--flyer-pages", type=int, default=5,
                   help="pages of Metro's flyer listing read first, about 54 items each (default 5, 0 = none)")
    c.add_argument("--dry-run", action="store_true", help="list terms and URLs; open no browser")
    args = p.parse_args(argv)
    cmd_collect(args)


if __name__ == "__main__":
    main()
