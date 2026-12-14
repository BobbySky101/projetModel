"""Offline tests for costs.py. No Mealie, no network."""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("costs", Path(__file__).with_name("costs.py"))
costs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(costs)


def product(code="p", price="5.00", size="", basis="", unit_price="", member="", regular="", weighted="false",
            warnings=""):
    return {"product_code": code, "price": price, "size": size, "unit_basis": basis, "unit_price": unit_price,
            "member_price": member, "regular_price": regular, "is_weighted": weighted, "warnings": warnings,
            "name": code}


def food(name="f", label=None, **extras):
    return {"id": name, "name": name, "label": {"name": label} if label else None, "extras": extras}


def line(f, qty, unit=None, note=""):
    return {"food": f, "quantity": qty, "unit": {"name": unit} if unit else None, "note": note}


# --- Metro side

@pytest.mark.parametrize("size,expected", [
    ("907 g", (907, "g")), ("1,8 kg", (1800, "g")), ("473 mL", (473, "ml")), ("2 L", (2000, "ml")),
    ("3 lb", (pytest.approx(3 * 453.592), "g")), ("3x80 g", (240, "g")), ("12x355 mL, Cons. 1,20 $/emb.", (4260, "ml")),
    ("6 unités - 375 g", (375, "g")), ("10 un - 610 g", (610, "g")), ("340 g, calibre 71-90", (340, "g")),
    ("12 un", (12, "item")), ("5 unités", (5, "item")), ("1 botte", (1, "item")),
    ("Vendu individuellement", (1, "item")), ("Vendue individuellement", (1, "item")),
    ("", None), ("Une barquette contient en moyenne 450 g", (450, "g")), ("4 par barquette", None),
])
def test_parse_size(size, expected):
    assert costs.parse_size(size) == expected


def test_effective_price_rules():
    assert costs.effective_price(product(price="5.79", member="4.99")) == 4.99
    assert costs.effective_price(product(price="6.00", regular="5.00", warnings="sale price above regular price")) == 5.0
    assert costs.effective_price(product(price="")) is None


def test_product_rate_from_size_beats_odd_basis():
    # A 10 lb bag that Metro prices "per unit": the size gives the real price per gram.
    assert costs.product_rate(product(price="4.98", size="10 lb", basis="un", unit_price="4.98")) == \
        (pytest.approx(4.98 / 4535.92), "g")
    assert costs.product_rate(product(price="4.20", size="12 un")) == (pytest.approx(0.35), "item")


def test_product_rate_weighted_and_fallback():
    # Sold by weight: the price per kg, scaled by a member price when there is one.
    assert costs.product_rate(product(price="1.32", unit_price="4.39", basis="kg", weighted="true")) == \
        (pytest.approx(0.00439), "g")
    assert costs.product_rate(product(price="2.00", member="1.00", unit_price="4.00", basis="kg", weighted="true")) == \
        (pytest.approx(0.002), "g")
    # Size unreadable: Metro's unit price.
    assert costs.product_rate(product(price="3.00", size="?", unit_price="0.50", basis="100ml")) == \
        (pytest.approx(0.005), "ml")
    assert costs.product_rate(product(price="", size="1 kg")) is None


# --- recipe side

def test_need_of_line():
    f = food()
    assert costs.need(line(f, 250, "gramme")) == (250, "g")
    assert costs.need(line(f, 1.5, "kilogramme")) == (1500, "g")
    assert costs.need(line(f, 2, "litre")) == (2000, "ml")
    assert costs.need(line(f, 0.25, "tasse")) == (62.5, "ml")
    assert costs.need(line(f, 3, "gousse")) == (15, "g")
    assert costs.need(line(f, 2, None)) == (2, "item")
    assert costs.need(line(f, 2, "boîte", "italiennes entières; 796 ml (28 oz) chacune")) == (1592, "ml")
    assert costs.need(line(f, 2, "paquet", "frais; de 350 g chacun")) == (700, "g")
    assert costs.need(line(f, 1, "boîte", "en dés")) == (None, "package size not in the note")
    assert costs.need(line(f, 0, None)) == (None, "no quantity")


# --- one line

def test_line_cost_direct_and_converted():
    rates = [(0.01, "g")]
    assert costs.line_cost((300, "g"), rates, food()) == (pytest.approx(3.0), "")
    assert costs.line_cost((100, "ml"), rates, food()) == (pytest.approx(1.0), "ml as g")
    # By count, product by weight: grams_per_item converts.
    assert costs.line_cost((2, "item"), rates, food(grams_per_item="150")) == (pytest.approx(3.0), "")
    assert costs.line_cost((2, "item"), rates, food()) == (None, "needs grams_per_item")
    # Weight needed, product per unit; a bunch holds 8 recipe items.
    assert costs.line_cost((3, "item"), [(2.0, "item")], food(items_per_unit="8")) == (pytest.approx(0.75), "")
    assert costs.line_cost((300, "g"), [(0.60, "item")], food(grams_per_item="150")) == (pytest.approx(1.2), "")


def test_line_cost_picks_cheapest_convertible():
    rates = [(0.02, "g"), (0.50, "item")]
    assert costs.line_cost((4, "item"), rates, food(grams_per_item="10")) == (pytest.approx(0.8), "")


# --- a recipe

def test_recipe_cost_scales_and_counts():
    oignon, sel, lime = food("oignon", grams_per_item="150", metro="o"), food("sel", "Épices"), food("lime", metro="l")
    r = {"name": "R", "slug": "r", "recipeServings": 2, "recipeIngredient": [
        line(oignon, 1), line(sel, 5, "gramme"), line(lime, 0), {"food": None, "note": "quartiers pour servir"}]}
    rows = {"o": product("o", price="3.00", size="1 kg"), "l": product("l", price="0.50", size="Vendu individuellement")}
    got = costs.recipe_cost(r, rows, portions=4)
    assert got["cost"] == pytest.approx(0.9)          # 150 g x 0.003 $/g = 0.45, x 4/2 portions
    assert got["staples"] == 1
    assert got["unpriced"] == []                       # lime with no quantity costs 0, like a Staple
    assert [ln["how"] for ln in got["lines"] if ln["food"] == "lime"] == ["no quantity: 0 $"]


def test_recipe_cost_unpriced_reasons():
    a, b = food("a"), food("b", metro="gone")
    r = {"name": "R", "slug": "r", "recipeServings": 4, "recipeIngredient": [line(a, 100, "gramme"), line(b, 100, "gramme")]}
    got = costs.recipe_cost(r, {}, portions=4)
    assert got["cost"] == 0
    assert [u["why"] for u in got["unpriced"]] == ["no Metro link", "linked Products not in this week's collections"]


def test_checkout_cost_buys_whole_packages_once_per_product():
    pates, boeuf = food("pâtes", metro="p"), food("boeuf", metro="b")
    rows = {"p": product("p", price="2.00", size="900 g"),
            "b": product("b", price="6.00", unit_price="10.00", basis="kg", weighted="true")}
    r1 = {"name": "A", "slug": "a", "recipeServings": 4, "recipeIngredient": [line(pates, 500, "gramme"), line(boeuf, 450, "gramme")]}
    r2 = {"name": "B", "slug": "b", "recipeServings": 4, "recipeIngredient": [line(pates, 500, "gramme")]}
    c1, c2 = costs.recipe_cost(r1, rows), costs.recipe_cost(r2, rows)
    assert c1["cost"] == pytest.approx(500 * 2 / 900 + 4.5)
    # 1000 g of pasta in 900 g bags: 2 bags; beef paid by weight.
    assert costs.checkout_cost([c1, c2]) == pytest.approx(2 * 2.00 + 4.5)
    assert costs.checkout_cost([c2]) == pytest.approx(2.00)


def test_in_product_units():
    assert costs.in_product_units((3, "item"), "g", food(grams_per_item="150")) == 450
    assert costs.in_product_units((300, "g"), "item", food(grams_per_item="150")) == 2
    assert costs.in_product_units((4, "item"), "item", food(items_per_unit="8")) == 0.5
    assert costs.in_product_units((2, "item"), "g", food()) is None


def test_checkout_cost_picks_the_cheapest_whole_package_not_the_best_rate():
    carotte = food("carotte", metro="small,big", grams_per_item="75")
    rows = {"small": product("small", price="1.99", size="2 lb"), "big": product("big", price="3.68", size="5 lb")}
    r = {"name": "R", "slug": "r", "recipeServings": 4, "recipeIngredient": [line(carotte, 1)]}
    c = costs.recipe_cost(r, rows)
    assert c["lines"][0]["product"]["product_code"] == "big"   # best rate for the Used cost
    assert costs.checkout_cost([c]) == pytest.approx(1.99)       # but buy the small bag
