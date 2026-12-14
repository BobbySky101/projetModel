"""Offline tests for link.py. No Mealie, no network."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("link", Path(__file__).with_name("link.py"))
link = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(link)


def food(name, label=None, **extras):
    return {"id": name, "name": name, "label": {"name": label} if label else None, "extras": extras}


def recipe(*foods):
    return {"recipeIngredient": [{"food": f} for f in foods] + [{"food": None, "note": "sel au goût"}]}


def test_staple_by_label_and_override():
    assert link.is_staple(food("cumin", "Épices"))
    assert link.is_staple(food("huile", "Huiles"))
    assert link.is_staple(food("soya", "Condiments"))
    assert not link.is_staple(food("oignon", "Fruits & Légumes"))
    assert link.is_staple(food("eau", "Boissons", staple="true"))
    assert not link.is_staple(food("pâte de cari", "Condiments", staple="false"))


def test_library_foods_keeps_used_non_staples_once():
    oignon, cumin, ail = food("oignon", "Fruits & Légumes"), food("cumin", "Épices"), food("ail")
    catalogue = [oignon, cumin, ail, food("unused")]
    got = link.library_foods([recipe(oignon, cumin), recipe(oignon, ail)], catalogue)
    assert [f["name"] for f in got] == ["ail", "oignon"]


def test_library_foods_reads_extras_from_the_catalogue():
    # A recipe line carries a copy of the food; the catalogue copy has the current extras.
    stale = food("eau", "Boissons")
    got = link.library_foods([recipe(stale)], [food("eau", "Boissons", staple="true")])
    assert got == []


def test_linked_and_search_term():
    assert not link.is_linked(food("oignon"))
    assert link.is_linked(food("oignon", metro="0628"))
    assert link.search_term(food("oignon")) == "oignon"
    assert link.search_term(food("jaune d'œuf", metro_search=" oeufs ")) == "oeufs"
    assert link.search_term(food("bœuf haché")) == "boeuf haché"


def test_terms_dedupe_by_normal_form():
    foods = [food("œuf"), food("jaune d'œuf", metro_search="Oeuf"), food("lime"), food("jus de lime", metro_search="lime")]
    terms = link.terms_for(foods)
    assert list(terms) == ["oeuf", "lime"]
    assert terms["oeuf"] == ["œuf", "jaune d'œuf"]


def test_chunks():
    assert link.chunks(list(range(5)), 2) == [[0, 1], [2, 3], [4]]
    assert link.chunks([], 60) == []


# --- link: candidates, answers, the interactive loop

HEADER = ("date,store,term,page,rank,product_code,name,brand,category,size,price,regular_price,sale_price,"
          "member_price,unit_price,unit_basis,regular_unit_price,approx,promo_type,is_weighted,url,warnings\n")


def csv_file(tmp_path, name, day, rows):
    lines = [f"{day},S,{t},1,{rank},{code},{n},,,,{p},,,,{p},{basis},,,,false,,\n"
             for t, rank, code, n, p, basis in rows]
    (tmp_path / name).write_text(HEADER + "".join(lines), encoding="utf-8")


def test_recent_rows_keeps_newest_collection_per_term(tmp_path):
    from datetime import date
    csv_file(tmp_path, "metro-prices-2026-12-01.csv", "2026-12-01", [("lime", 1, "old", "Lime vieille", "1", "un")])
    csv_file(tmp_path, "metro-prices-2026-12-10.csv", "2026-12-10",
             [("oignon", 1, "a", "Oignon A", "1", "kg"), ("lime", 1, "l1", "Lime", "0.5", "un")])
    csv_file(tmp_path, "metro-prices-2026-12-14.csv", "2026-12-14", [("Oignon", 1, "b", "Oignon B", "2", "kg")])
    got = link.recent_rows(tmp_path, date(2026, 12, 14))
    assert [r["product_code"] for r in got["oignon"]] == ["b"]   # the newer collection wins for a term
    assert [r["product_code"] for r in got["lime"]] == ["l1"]    # 12-01 is older than 7 days


def test_parse_answer():
    assert link.parse_answer("1 3", 5) == ("link", [0, 2])
    assert link.parse_answer(" 2,2 ", 5) == ("link", [1])
    assert link.parse_answer("s", 5) == ("skip", None)
    assert link.parse_answer("STAPLE", 5) == ("staple", None)
    assert link.parse_answer("q", 5) == ("quit", None)
    assert link.parse_answer("6", 5) is None
    assert link.parse_answer("", 5) is None
    assert link.parse_answer("abc", 5) is None


def test_count_lines():
    oignon = food("oignon")
    r = {"recipeIngredient": [{"food": oignon, "quantity": 1, "unit": None},
                              {"food": oignon, "quantity": 100, "unit": {"name": "gramme"}},
                              {"food": oignon, "quantity": 0, "unit": None}]}
    assert link.count_lines(oignon, [r]) == 1


def run_link(foods, recipes, rows, answers):
    saved, out = [], []
    it = iter(answers)
    link.link_loop(foods, recipes, rows, ask=lambda _: next(it), save=lambda f, upd: saved.append((f["name"], upd)),
                   show=out.append)
    return saved, "\n".join(out)


def test_link_loop_links_skips_and_asks_grams():
    oignon, lime, poivre = food("oignon"), food("lime"), food("poivre rose")
    recipes = [{"recipeIngredient": [{"food": oignon, "quantity": 1, "unit": None},
                                     {"food": lime, "quantity": 1, "unit": None}]}]
    rows = {"oignon": [{"product_code": "4082", "name": "Oignon", "unit_basis": "kg", "price": "1.32", "unit_price": "4.39"},
                       {"product_code": "0599", "name": "Oignons 5 lb", "unit_basis": "100g", "price": "3.68", "unit_price": "0.16"}],
            "lime": [{"product_code": "4048", "name": "Lime", "unit_basis": "un", "price": "0.50", "unit_price": "0.50"}]}
    saved, out = run_link([oignon, lime, poivre], recipes, rows, ["1 2", "x", "150", "1", "q"])
    assert saved == [("oignon", {"metro": "4082,0599", "grams_per_item": "150"}),
                     ("lime", {"metro": "4048"})]          # sold per unit: no grams question
    assert "no candidates" in out                          # poivre rose: nothing searched, skipped
    assert "not a number" in out


def test_link_loop_staple_and_quit():
    a, b = food("a"), food("b")
    rows = {"a": [{"product_code": "1", "name": "A", "unit_basis": "un", "price": "1", "unit_price": "1"}],
            "b": [{"product_code": "2", "name": "B", "unit_basis": "un", "price": "1", "unit_price": "1"}]}
    saved, _ = run_link([a, b], [], rows, ["staple", "q"])
    assert saved == [("a", {"staple": "true"})]
