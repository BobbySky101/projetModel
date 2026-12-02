"""Offline check of the plain-code parser against the fixtures. No Mealie, no model.

    python -m pytest -c NUL --rootdir . tools/mealie-agent/test_parse.py

The 2026-12-01 results are the floor: 41 of 42 lines on chili and cipate, 43 of 45 on the
holdout recipes. A change to regex_parse.py must not go below them.
"""
import direct
import regex_parse

FLOOR = {"chili": 21, "cipate": 20, "carottes": 9, "macaronis": 5, "lentilles": 10, "melasse": 19}


def full(recipe):
    import json
    gold = json.loads((direct.HERE / "fixtures" / f"{recipe}.json").read_text(encoding="utf-8"))
    items = [regex_parse.parse_line(x) for x in direct.fixture_lines(recipe)]
    return direct.full_rows(items, gold)


def test_no_recipe_below_its_floor():
    got = {r: full(r) for r in FLOOR}
    assert all(got[r] >= FLOOR[r] for r in FLOOR), got


def test_lines_the_parser_must_get_right():
    cases = {
        "7,5 ml (1 1/2 c. à thé) de cumin moulu": (7.5, "ml", "cumin moulu"),
        "1/2 poivron rouge, épépiné": (0.5, "", "poivron rouge"),
        "2 gousses d’ail, hachées": (2, "gousses", "ail"),
        "Beurre, pour badigeonner": (None, "", "Beurre"),
    }
    for line, want in cases.items():
        x = regex_parse.parse_line(line)
        assert (x["quantity"], x["unit"], x["food"]) == want, line
