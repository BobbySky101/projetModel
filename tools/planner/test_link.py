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
