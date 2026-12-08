"""Metro prices for an ingredient list, read from metro.ca search pages.

Metro refuses plain HTTP clients (403), so this drives a real Chrome window with
Playwright, using its own profile in tools/flyer/chrome-profile/ (git-ignored).
Prices depend on the store chosen in that profile.

    python tools/flyer/metro_prices.py setup        # pick your store once, then close the window
    python tools/flyer/metro_prices.py run          # search each term, write a dated CSV
    python tools/flyer/metro_prices.py run --mealie --limit 10 --max-terms 60
    python tools/flyer/metro_prices.py run --dry-run

Terms come from tools/flyer/ingredients.txt (one per line, # for comments) and,
with --mealie, from Mealie's food list. Output: tools/flyer/data/metro-prices-DATE.csv

The run is slow on purpose (5-10 s between searches), capped by --max-terms, and
stops at the first sign of blocking (403/429, challenge page, missing store).
Metro's terms on automated reading are unclear: keep runs small and supervised.
"""
import argparse
import csv
import random
import re
import sys
import time
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
PROFILE = HERE / "chrome-profile"
DATA_DIR = HERE / "data"
TERMS_FILE = HERE / "ingredients.txt"
BASE = "https://www.metro.ca"
SEARCH_URL = BASE + "/epicerie-en-ligne/recherche?filter={}"
SKIP_CATEGORIES = {"PL01"}  # delivery pass: shown first on every search
DELAY = (5, 10)
BLOCK_WORDS = ("captcha", "access denied", "pardon our interruption", "accès refusé", "request unsuccessful")

COLUMNS = [
    "date", "store", "term", "rank", "product_code", "name", "brand", "category", "size",
    "price", "regular_price", "sale_price", "member_price", "unit_price", "unit_basis",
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
    before = to_decimal(_text(tile.select_one(".pricing__before-price")))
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

    if promo_el is not None and before is None:
        warnings.append("sale without a regular price")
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
        "regular_price": before if before is not None else price,
        "sale_price": price if promo_el is not None else None,
        "member_price": member,
        "unit_price": unit,
        "unit_basis": basis,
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
        if len(rows) >= limit:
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


# --- browser

def open_browser(pw):
    PROFILE.mkdir(exist_ok=True)
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE), channel="chrome", headless=False, locale="fr-CA",
        viewport={"width": 1280, "height": 900},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return ctx, page


def check_blocked(page, status):
    if status in (403, 429):
        raise Stop(f"Metro answered HTTP {status}")
    head = (page.title() + " " + page.inner_text("body")[:2000]).casefold()
    for word in BLOCK_WORDS:
        if word in head:
            raise Stop(f"challenge or block page ('{word}')")


def fetch(page, term):
    url = SEARCH_URL.format(quote(term))
    resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
    check_blocked(page, resp.status if resp else None)
    try:
        page.wait_for_selector(".default-product-tile", timeout=20000)
    except Exception:
        check_blocked(page, None)
        raise Stop(f"no product tiles on the page for '{term}' (layout change or block?)")
    return page.content()


def cmd_setup(_args):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        ctx, page = open_browser(pw)
        page.goto(BASE + "/epicerie-en-ligne", wait_until="domcontentloaded")
        print("Chrome is open. Choose your store (Changer de magasin), then close the window.")
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        try:
            ctx.close()
        except Exception:
            pass
    print(f"Profile saved in {PROFILE}")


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


def cmd_run(args):
    terms = read_terms(args.terms)
    extra = []
    if args.mealie:
        extra = mealie_terms()
        print(f"Mealie: {len(extra)} food names")
    terms = merge_terms(terms, extra)
    if not terms:
        raise SystemExit(f"No terms. Add some to {args.terms}")
    if len(terms) > args.max_terms:
        print(f"{len(terms)} terms; only the first {args.max_terms} will be searched (--max-terms)")
        terms = terms[: args.max_terms]

    if args.dry_run:
        for t in terms:
            print(f"{t}\t{SEARCH_URL.format(quote(t))}")
        print(f"{len(terms)} terms, no browser opened")
        return

    from playwright.sync_api import sync_playwright

    today = date.today()
    rows, empty, warned, stop, store, done = [], [], 0, None, None, 0
    with sync_playwright() as pw:
        ctx, page = open_browser(pw)
        try:
            for i, term in enumerate(terms):
                if i:
                    time.sleep(random.uniform(*DELAY))
                html = fetch(page, term)
                page_store, found, _ = parse_page(html, args.limit)
                if not page_store:
                    raise Stop("no store name on the page: run 'setup' and choose a store")
                if store is None:
                    store = page_store
                    print(f"Store: {store}")
                elif page_store != store:
                    raise Stop(f"store changed from '{store}' to '{page_store}'")
                done += 1
                if not found:
                    empty.append(term)
                for rank, r in enumerate(found, 1):
                    warned += bool(r["warnings"])
                    rows.append({"date": today.isoformat(), "store": store, "term": term, "rank": rank, **r})
                print(f"[{i + 1}/{len(terms)}] {term}: {len(found)} products")
        except Stop as e:
            stop = str(e)
        except KeyboardInterrupt:
            stop = "interrupted (Ctrl+C)"
        finally:
            try:
                ctx.close()
            except Exception:
                pass

    path = output_path(today)
    write_csv(path, rows)
    print(f"\nSearched {done} of {len(terms)} terms; {len(rows)} rows -> {path}")
    if empty:
        print(f"No results: {', '.join(empty)}")
    if warned:
        print(f"{warned} rows have warnings (see the 'warnings' column)")
    if stop:
        print(f"STOPPED: {stop}")
        sys.exit(2)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="open Chrome with the scraper profile to choose a store")
    r = sub.add_parser("run", help="search each term and write a CSV")
    r.add_argument("--terms", type=Path, default=TERMS_FILE)
    r.add_argument("--mealie", action="store_true", help="add Mealie's food names")
    r.add_argument("--limit", type=int, default=10, help="results kept per term (default 10)")
    r.add_argument("--max-terms", type=int, default=60, help="terms searched per run (default 60)")
    r.add_argument("--dry-run", action="store_true", help="list terms and URLs; open no browser")
    args = p.parse_args(argv)
    {"setup": cmd_setup, "run": cmd_run}[args.cmd](args)


if __name__ == "__main__":
    main()
