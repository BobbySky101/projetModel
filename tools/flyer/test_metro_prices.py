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
