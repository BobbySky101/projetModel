"""Offline tests for metro_prices.py parsing. No browser, no network."""
import importlib.util
from decimal import Decimal
from pathlib import Path

_spec = importlib.util.spec_from_file_location("metro_prices", Path(__file__).with_name("metro_prices.py"))
mp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mp)

HTML = (Path(__file__).parent / "fixtures" / "metro-search-sample.html").read_text(encoding="utf-8")


def rows(limit=10, html=HTML):
    store, found, skipped = mp.parse_page(html, limit)
    return store, {r["product_code"]: r for r in found}, skipped


def test_store_and_delivery_pass_skipped():
    store, found, skipped = rows()
    assert store == "Alimentation Johny Bélair Inc."
    assert skipped == 1
    assert "14088" not in found
    assert list(found) == ["055872026016", "244968", "4173"]  # Metro's order kept


def test_regular_item():
    r = rows()[1]["055872026016"]
    assert r["price"] == Decimal("8.16")
    assert r["regular_price"] == Decimal("8.16")
    assert r["sale_price"] is None and r["member_price"] is None
    assert (r["unit_price"], r["unit_basis"]) == (Decimal("0.20"), "100ml")
    assert r["size"] == "4 L" and r["brand"] == "Natrel"
    assert r["url"].endswith("/p/055872026016")
    assert r["warnings"] == ""


def test_member_and_sale_prices_kept_apart():
    r = rows()[1]["244968"]
    assert r["regular_price"] == Decimal("5.99")
    assert r["price"] == r["sale_price"] == Decimal("5.79")
    assert r["member_price"] == Decimal("5.49")
    assert (r["unit_price"], r["unit_basis"]) == (Decimal("1.86"), "100g")  # sale unit price, not member
    assert r["promo_type"] == "METRO_ABSOLUTE_DISCOUNT_PROMO"
    assert r["warnings"] == ""


def test_weighted_item():
    r = rows()[1]["4173"]
    assert r["name"] == "Pomme, Gala"
    assert r["price"] == Decimal("1.02") and r["approx"] == "yes"
    assert (r["unit_price"], r["unit_basis"]) == (Decimal("6.59"), "kg")
    assert r["is_weighted"] == "true"


def test_limit():
    _, found, _ = rows(limit=2)
    assert list(found) == ["055872026016", "244968"]


def test_missing_price_is_flagged_not_guessed():
    html = HTML.replace('<span class="price-update">8,16 $</span>', '<span class="price-update">—</span>')
    r = rows(html=html)[1]["055872026016"]
    assert r["price"] is None and r["regular_price"] is None
    assert "no shelf price" in r["warnings"]


def test_no_results_page():
    start = HTML.index("<!-- regular item")
    end = HTML.index("</div>\n</body>")
    store, found, skipped = rows(html=HTML[:start] + HTML[end:])
    assert found == {} and skipped == 1 and store


def test_to_decimal():
    assert mp.to_decimal("Prix régulier 5,99 $ ch.") == Decimal("5.99")
    assert mp.to_decimal("1 299,00 $") == Decimal("1299.00")
    assert mp.to_decimal("") is None


def test_terms_merge_ignores_case_and_accents(tmp_path):
    f = tmp_path / "t.txt"
    f.write_text("# comment\nCrème 35 %\n\nlait  # inline\n", encoding="utf-8")
    assert mp.read_terms(f) == ["Crème 35 %", "lait"]
    assert mp.merge_terms(["Crème 35 %", "lait"], ["creme 35 %", "Lait", "oeufs"]) == ["Crème 35 %", "lait", "oeufs"]


# --- listener and run loop (no browser: a fake fetch stands in for Chrome)

import json as _json
import urllib.request
from datetime import date

import pytest


def post(port, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/page", data=body.encode(), method="POST",
                                 headers={"Content-Type": "text/plain"})
    try:
        return urllib.request.urlopen(req, timeout=5).status
    except urllib.error.HTTPError as e:
        return e.code


def test_listener_round_trip_and_token_check():
    lst = mp.Listener()
    try:
        url = lst.url(mp.SEARCH_URL.format(mp.quote("pâtes")), 3)
        assert url.startswith("https://www.metro.ca/epicerie-en-ligne/recherche?filter=p%C3%A2tes#metro-prices&")
        assert f"port={lst.port}" in url and f"token={lst.token}" in url
        assert post(lst.port, _json.dumps({"id": "3", "token": "wrong", "status": "ok", "html": "x"})) == 403
        assert post(lst.port, "not json") == 400
        assert post(lst.port, _json.dumps({"id": "2", "token": lst.token})) == 204   # stale id: ignored
        assert post(lst.port, _json.dumps({"id": "3", "token": lst.token, "status": "ok", "html": HTML})) == 204
        msg = lst.wait(3, timeout=2)
        assert msg["html"] == HTML
        assert lst.wait(4, timeout=0.2) is None
    finally:
        lst.close()


def test_page_html_reasons():
    assert mp.page_html({"status": "ok", "html": "<b>"}, "lait") == "<b>"
    with pytest.raises(mp.Stop, match="no page received"):
        mp.page_html(None, "lait")
    with pytest.raises(mp.Stop, match="block page"):
        mp.page_html({"status": "no-tiles", "title": "Access Denied", "text": ""}, "lait")
    with pytest.raises(mp.Stop, match="no product tiles"):
        mp.page_html({"status": "no-tiles", "title": "Metro", "text": "?"}, "lait")


def run(pages, flyer_pages=0, limit=10):
    def fetch(i, job):
        page = pages[i]
        if isinstance(page, Exception):
            raise page
        return page
    jobs = mp.make_jobs([f"t{i}" for i in range(len(pages) - flyer_pages)], limit, flyer_pages)
    return mp.collect(jobs, fetch, date(2026, 12, 7), pause=lambda: None, log=lambda *_: None)


def test_collect_rows_and_empty_terms():
    empty = HTML[:HTML.index("<!-- regular item")] + HTML[HTML.index("</div>\n</body>"):]
    res = run([HTML, empty])
    assert res["stop"] is None and res["done"] == 2 and res["empty"] == ["t1"]
    assert [r["rank"] for r in res["rows"]] == [1, 2, 3]
    assert {r["store"] for r in res["rows"]} == {"Alimentation Johny Bélair Inc."}
    assert res["rows"][0]["date"] == "2026-12-07" and res["rows"][0]["term"] == "t0"


def test_collect_stops_and_keeps_what_it_has():
    other = HTML.replace("Alimentation Johny Bélair Inc.", "Metro Plus Autre")
    res = run([HTML, other, HTML])
    assert res["done"] == 1 and len(res["rows"]) == 3
    assert "store changed" in res["stop"]
    res = run([HTML, mp.Stop("no page received"), HTML])
    assert res["done"] == 1 and res["stop"] == "no page received"


def test_collect_stops_without_store():
    res = run([HTML.replace("Alimentation Johny Bélair Inc.", "")])
    assert res["done"] == 0 and "no store name" in res["stop"]


def test_flyer_jobs_come_first_and_keep_every_tile():
    jobs = mp.make_jobs(["lait"], 10, 3)
    assert [(j["term"], j["page"], j["limit"]) for j in jobs] == [
        ("circulaire", 1, None), ("circulaire", 2, None), ("circulaire", 3, None), ("lait", 1, 10)]
    assert jobs[0]["url"].startswith("https://www.metro.ca/epicerie-en-ligne/circulaire?sortOrder=relevance&filter=")
    assert jobs[1]["url"].startswith("https://www.metro.ca/epicerie-en-ligne/circulaire-page-2?")
    assert "Circulaire%20et%20promotions" in jobs[0]["url"]
    assert mp.make_jobs(["lait"], 10, 0)[0]["term"] == "lait"

    res = run([HTML, HTML, HTML], flyer_pages=2, limit=1)
    flyer = [r for r in res["rows"] if r["term"] == "circulaire"]
    assert [(r["page"], r["rank"]) for r in flyer] == [(1, 1), (1, 2), (1, 3), (2, 1), (2, 2), (2, 3)]
    assert len([r for r in res["rows"] if r["term"] == "t0"]) == 1   # --limit applies to searches only


WEIGHTED_PROMO = """<span class="cartStoreInfo">Alimentation Johny Bélair Inc.</span>
<div class="default-product-tile" data-product-code="777" data-product-name="Dinde entière surgelée"
     data-is-weighted="true" data-promotion-type="METRO_ABSOLUTE_DISCOUNT_PROMO">
  <span class="head__title">Dinde entière surgelée</span>
  <div class="content__pricing">
    <div class="pricing__before-price"><span class="invisible-text">Prix régulier</span><span>11,00 $ /<abbr>kg</abbr></span><span>4,99 $ /<abbr>lb.</abbr></span></div>
    <div class="pricing__sale-price promo-price"><span class="price-update">32,94 $</span><span><abbr>env.</abbr><abbr>ch.</abbr></span></div>
    <div class="pricing__secondary-price promo-price"><span>5,49 $ /<abbr>kg</abbr></span><span>2,49 $ /<abbr>lb.</abbr></span></div>
  </div>
</div>"""


def test_weighted_promo_regular_price_per_kg_is_not_an_item_price():
    _, rows_, _ = mp.parse_page(WEIGHTED_PROMO, 10)
    r = rows_[0]
    assert r["price"] == r["sale_price"] == Decimal("32.94") and r["approx"] == "yes"
    assert r["regular_price"] is None                      # never 11.00: that is per kg
    assert r["regular_unit_price"] == Decimal("11.00")
    assert (r["unit_price"], r["unit_basis"]) == (Decimal("5.49"), "kg")
    assert r["warnings"] == "regular price only per kg"
