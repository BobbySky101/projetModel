"""Offline tests for plan.py. No Mealie, no network."""
import importlib.util
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
_spec = importlib.util.spec_from_file_location("plan", Path(__file__).with_name("plan.py"))
plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan)


def recipe(slug, tag="Principal : Porc", prep=30, cook=30, extra_tags=()):
    tags = ([{"name": tag}] if tag else []) + [{"name": t} for t in extra_tags]
    return {"slug": slug, "name": slug, "tags": tags, "prepTimeSeconds": prep and prep * 60,
            "performTimeSeconds": cook and cook * 60}


def cand(slug, tag, cost, unpriced=False):
    return {"slug": slug, "tag": tag, "cost": cost, "unpriced": ["x"] if unpriced else [], "recipe": {"name": slug}}


def test_main_tag():
    assert plan.main_tag(recipe("a")) == "Porc"
    assert plan.main_tag(recipe("a", tag=None)) is None
    assert plan.main_tag(recipe("a", extra_tags=["Principal : Bœuf"])) is None   # two main tags: not usable
    assert plan.main_tag(recipe("a", extra_tags=["Rapide"])) == "Porc"


def test_filter_recipes():
    recipes = [recipe("ok"), recipe("long-prep", prep=150), recipe("no-tag", tag=None), recipe("recent"),
               recipe("no-prep", prep=None), recipe("slow", cook=360)]
    kept, dropped = plan.filter_recipes(recipes, recent={"recent"}, prep_limit=120)
    assert [r["slug"] for r in kept] == ["ok", "no-prep", "slow"]
    assert dropped == {"no main-ingredient tag": 1, "prep over 120 min": 1, "cooked in the last 3 weeks": 1}


def test_choose_one_per_tag_cheapest_and_unpriced_last():
    cands = [cand("p1", "Porc", 8), cand("p2", "Porc", 5), cand("b1", "Bœuf", 9), cand("v1", "Végé", 2, unpriced=True),
             cand("v2", "Végé", 12), cand("o1", "Œufs", 7), cand("l1", "Poisson", 20)]
    got = plan.choose(cands, 3)
    assert [c["slug"] for c in got] == ["p2", "o1", "b1"]
    got = plan.choose(cands, 5)
    assert [c["slug"] for c in got] == ["p2", "o1", "b1", "v2", "l1"]   # v1 unpriced loses to priced v2
    assert len(plan.choose(cands[:2], 5)) == 1                          # only one tag available


def test_alternatives_keep_tags_distinct():
    cands = [cand("p1", "Porc", 8), cand("p2", "Porc", 5), cand("b1", "Bœuf", 9), cand("o1", "Œufs", 7),
             cand("v1", "Végé", 2, unpriced=True)]
    chosen = plan.choose(cands, 2)                        # p2, o1
    alts = plan.alternatives(cands, chosen, 0)            # replace p2: anything but Œufs and what's chosen
    assert [c["slug"] for c in alts] == ["p1", "b1", "v1"]


def test_reason_and_flags():
    cands = [cand("p1", "Porc", 8), cand("p2", "Porc", 5)]
    assert plan.reason(cands[1], cands) == "cheapest Porc dinner (next: p1, 8.00 $)"
    assert plan.reason(cands[0], cands[:1]) == "only Porc dinner"
    assert plan.flags(recipe("x", cook=360), {"unpriced": []}) == ["long cook: 6 h"]
    assert plan.flags(recipe("x", prep=None, cook=10), {"unpriced": [{"food": "fenouil"}]}) == \
        ["no prep time", "unpriced: fenouil"]


def test_dates_and_scale():
    assert plan.dinner_dates(date(2026, 12, 15), 3) == [date(2026, 12, 15), date(2026, 12, 16), date(2026, 12, 17)]
    assert plan.scale({"recipeServings": 6}, 4) == 4 / 6
    assert plan.scale({"recipeServings": None}, 4) == 1


def test_settings_roundtrip(tmp_path):
    p = tmp_path / "settings.json"
    s = plan.load_settings(p)
    assert s == plan.DEFAULTS
    s["budget"] = 60.0
    plan.save_settings(p, s)
    assert plan.load_settings(p)["budget"] == 60.0
