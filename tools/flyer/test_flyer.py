import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("flyer", Path(__file__).with_name("flyer.py"))
flyer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(flyer)

START, END = date(2026, 12, 3), date(2026, 12, 9)


def make(tmp_path, *rows, encoding="utf-8-sig", delimiter=","):
    path = flyer.create(tmp_path, START, END, date(2026, 12, 2))
    lines = [delimiter.join(flyer.COLUMNS), *rows]
    path.write_bytes("\r\n".join(lines).encode(encoding))
    return path


@pytest.mark.parametrize("text", ["5.99", "5,99"])
def test_dot_and_comma(text):
    assert flyer.parse_number(text, 2) == Decimal("5.99")


@pytest.mark.parametrize("text", ["abc", "0", "-1", "1,299", "1,299.00", "NaN", "5."])
def test_bad_numbers(text):
    with pytest.raises(ValueError):
        flyer.parse_number(text, 2)


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-8", "cp1252"])
def test_accents_survive_each_encoding(tmp_path, encoding):
    deals, errors, _ = flyer.read_deals(make(tmp_path, "Bœuf haché,5.99,,,,,", encoding=encoding))
    assert not errors
    assert deals[0]["item"] == "Bœuf haché"


def test_semicolon_file_with_decimal_comma(tmp_path):
    deals, errors, _ = flyer.read_deals(make(tmp_path, "Lait;5,99;;2;L;;", delimiter=";"))
    assert not errors
    assert deals[0]["price"] == Decimal("5.99")


@pytest.mark.parametrize("cells, expected", [
    (["a", "5.00", "2", "500", "g", "", ""], ("0.50", "100 g")),
    (["a", "4.99", "", "1", "lb", "", ""], ("1.10", "100 g")),
    (["a", "6", "", "1.5", "L", "", ""], ("0.40", "100 ml")),
    (["a", "3", "", "12", "un", "", ""], ("0.25", "un")),
])
def test_unit_price(cells, expected):
    deal, errors, _ = flyer.parse_row(cells)
    assert not errors
    value, label = flyer.unit_price(deal)
    assert (f"{value:.2f}", label) == expected


def test_no_size_has_no_unit_price():
    assert flyer.unit_price(flyer.parse_row(["a", "5", "", "", "", "", ""])[0]) is None


@pytest.mark.parametrize("cells", [
    ["", "5", "", "", "", "", ""],
    ["a", "", "", "", "", "", ""],
    ["a", "5", "1.5", "", "", "", ""],
    ["a", "5", "0", "", "", "", ""],
    ["a", "5", "", "450", "", "", ""],
    ["a", "5", "", "", "g", "", ""],
    ["a", "5", "", "1", "oz", "", ""],
    ["a", "5", "99", "", "", "", "", ""],  # unquoted 5,99 shifts the cells
])
def test_bad_rows(cells):
    deal, errors, _ = flyer.parse_row(cells)
    assert deal is None and errors


@pytest.mark.parametrize("cells, warned", [
    (["a", "5", "2", "", "", "3", ""], False),
    (["a", "5", "2", "", "", "2.50", ""], True),
    (["a", "599", "", "", "", "", ""], True),
])
def test_warnings(cells, warned):
    assert bool(flyer.parse_row(cells)[2]) is warned


def test_check_reports_line_and_leaves_file(tmp_path, capsys):
    path = make(tmp_path, "Lait,5,,,,,", ",,,,,,", "Pain,x,,,,,", "lait,4,,,,,")
    before = path.read_bytes()
    assert flyer.main(["--data-dir", str(tmp_path), "check"]) == 1
    out = capsys.readouterr().out
    assert "line 4: price" in out and "line 5: same item as line 2" in out
    assert path.read_bytes() == before


@pytest.mark.parametrize("day, shown", [
    ("2026-12-02", False), ("2026-12-03", True), ("2026-12-09", True), ("2026-12-10", False),
])
def test_date_boundaries(tmp_path, capsys, day, shown):
    make(tmp_path, "Lait,5,,,,,")
    flyer.main(["--data-dir", str(tmp_path), "show", "--date", day])
    assert ("Lait" in capsys.readouterr().out) is shown


def test_next_week_does_not_hide_this_week(tmp_path, capsys):
    make(tmp_path, "Lait,5,,,,,")
    flyer.create(tmp_path, date(2026, 12, 10), date(2026, 12, 16), START)
    flyer.main(["--data-dir", str(tmp_path), "show", "--date", "2026-12-09"])
    assert "Lait" in capsys.readouterr().out


def test_show_fails_on_missing_dates(tmp_path):
    make(tmp_path, "Lait,5,,,,,").with_suffix(".json").unlink()
    assert flyer.main(["--data-dir", str(tmp_path), "show", "--date", "2026-12-05"]) == 1


def test_no_overwrite(tmp_path):
    path = make(tmp_path, "Lait,5,,,,,")
    before = path.read_bytes()
    with pytest.raises(flyer.FlyerError):
        flyer.create(tmp_path, START, END, START)
    assert path.read_bytes() == before


def test_end_before_start(tmp_path):
    with pytest.raises(flyer.FlyerError):
        flyer.create(tmp_path, END, START, START)


def test_bad_header(tmp_path):
    path = make(tmp_path)
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    assert flyer.read_deals(path)[1]
