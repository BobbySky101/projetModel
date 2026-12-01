"""Hand-typed weekly flyer deals: new, check, show. Standard library only."""

import argparse
import csv
import io
import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

COLUMNS = ["item", "price", "for_qty", "size", "unit", "regular_price", "note"]
DATA_DIR = Path(__file__).resolve().parent / "data"
STORE = "metro"
PRICE_WARNING = 100

# unit -> (factor to the base unit, base amount the price is shown for, label)
UNITS = {
    "g": (Decimal(1), 100, "100 g"),
    "kg": (Decimal(1000), 100, "100 g"),
    "lb": (Decimal("453.59237"), 100, "100 g"),
    "ml": (Decimal(1), 100, "100 ml"),
    "l": (Decimal(1000), 100, "100 ml"),
    "un": (Decimal(1), 1, "un"),
}


class FlyerError(Exception):
    pass


def parse_number(text, decimals):
    """Accept 5.99 and 5,99. Too many decimals is an error: 1,299 is ambiguous."""
    if not re.fullmatch(rf"[0-9]+([.,][0-9]{{1,{decimals}}})?", text):
        raise ValueError(f"'{text}' is not a number like 5.99")
    value = Decimal(text.replace(",", "."))
    if value <= 0:
        raise ValueError(f"'{text}' must be above 0")
    return value


def parse_row(cells):
    """Return (deal, errors, warnings). The deal is None when there are errors."""
    if len(cells) != len(COLUMNS):
        return None, [f"expected {len(COLUMNS)} cells, found {len(cells)}"], []
    raw = dict(zip(COLUMNS, (c.strip() for c in cells)))
    errors, warnings = [], []

    def number(name, decimals, default=None):
        if not raw[name]:
            return default
        try:
            return parse_number(raw[name], decimals)
        except ValueError as e:
            errors.append(f"{name}: {e}")
            return None

    if not raw["item"]:
        errors.append("item is missing")
    if not raw["price"]:
        errors.append("price is missing")
    price = number("price", 2)
    regular = number("regular_price", 2)
    size = number("size", 3)
    qty = 1
    if raw["for_qty"]:
        if re.fullmatch(r"[0-9]+", raw["for_qty"]) and int(raw["for_qty"]) > 0:
            qty = int(raw["for_qty"])
        else:
            errors.append(f"for_qty: '{raw['for_qty']}' is not a whole number above 0")
    unit = raw["unit"].lower()
    if unit and unit not in UNITS:
        errors.append(f"unit: '{raw['unit']}' is not one of g, kg, lb, ml, L, un")
    if bool(raw["size"]) != bool(unit):
        errors.append("size and unit must both be filled or both be blank")
    if errors:
        return None, errors, warnings

    if price > PRICE_WARNING:
        warnings.append(f"price {price} is high. In Excel, type 5.99, not 5,99")
    if regular is not None and regular <= price / qty:
        warnings.append("regular_price is not above the deal price")
    deal = {"item": raw["item"], "price": price, "for_qty": qty, "size": size,
            "unit": unit, "regular_price": regular, "note": raw["note"]}
    return deal, errors, warnings


def read_deals(path):
    """Return (deals, errors, warnings); messages carry the line number."""
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # Excel's plain "CSV" format
    header = text.split("\n", 1)[0]
    delimiter = ";" if ";" in header else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    deals, errors, warnings, seen = [], [], [], {}
    if [c.strip() for c in next(reader, [])] != COLUMNS:
        return [], [f"line 1: the header must be {','.join(COLUMNS)}"], []
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        line = reader.line_num
        deal, row_errors, row_warnings = parse_row(cells)
        errors += [f"line {line}: {e}" for e in row_errors]
        warnings += [f"line {line}: {w}" for w in row_warnings]
        if deal:
            key = deal["item"].casefold()
            if key in seen:
                warnings.append(f"line {line}: same item as line {seen[key]}")
            seen.setdefault(key, line)
            deals.append(deal)
    return deals, errors, warnings


def unit_price(deal):
    """Return (price per base amount, label), or None without a size."""
    if deal["size"] is None:
        return None
    factor, amount, label = UNITS[deal["unit"]]
    return deal["price"] / deal["for_qty"] / (deal["size"] * factor) * amount, label


def read_meta(path):
    meta_path = path.with_suffix(".json")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return {**meta, "from": date.fromisoformat(meta["from"]),
                "to": date.fromisoformat(meta["to"])}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise FlyerError(f"cannot read the flyer dates in {meta_path}: {e}") from e


def create(data_dir, start, end, today):
    if end < start:
        raise FlyerError("--to is before --from")
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / f"{STORE}-{start}.csv"
    meta_path = path.with_suffix(".json")
    for p in (path, meta_path):
        if p.exists():
            raise FlyerError(f"{p} already exists, nothing was changed")
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerow(COLUMNS)
    meta = {"store": STORE, "from": str(start), "to": str(end),
            "source": "manual", "entered": str(today)}
    with meta_path.open("x", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    return path


def flyers(data_dir):
    return sorted(data_dir.glob(f"{STORE}-*.csv"))


def current_flyers(paths, day):
    return [p for p in paths if read_meta(p)["from"] <= day <= read_meta(p)["to"]]


def cmd_check(path):
    read_meta(path)
    deals, errors, warnings = read_deals(path)
    print(path)
    for e in errors:
        print(f"ERROR   {e}")
    for w in warnings:
        print(f"warning {w}")
    print(f"{len(deals)} valid deals, {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


def cmd_show(paths, day):
    current = current_flyers(paths, day)
    if not current:
        print(f"No flyer is valid on {day}.")
        return 1
    status = 0
    for path in current:
        meta = read_meta(path)
        deals, errors, _ = read_deals(path)
        print(f"{meta['store']}, {meta['from']} to {meta['to']}")
        for d in deals:
            price = f"{d['for_qty']} for {d['price']}" if d["for_qty"] > 1 else f"{d['price']}"
            per = unit_price(d)
            per_text = f"{per[0]:.2f}/{per[1]}" if per else ""
            print(f"  {d['item']:<35} {price:>12} {per_text:>14}  {d['note']}".rstrip())
        if errors:
            print(f"  {len(errors)} errors were found, and those rows are not shown. Run: check")
            status = 1
    return status


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("new", help="create an empty flyer file")
    p.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    p.add_argument("--to", dest="end", type=date.fromisoformat, required=True)
    p = sub.add_parser("check", help="validate a file (default: the newest)")
    p.add_argument("file", type=Path, nargs="?")
    p = sub.add_parser("show", help="list the deals valid on a day (default: today)")
    p.add_argument("file", type=Path, nargs="?")
    p.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    try:
        if args.command == "new":
            print(create(args.data_dir, args.start, args.end, date.today()))
            return 0
        paths = [args.file] if args.file else flyers(args.data_dir)
        if not paths:
            raise FlyerError(f"no flyer in {args.data_dir}. Run: new")
        if args.command == "check":
            return cmd_check(paths[-1])
        return cmd_show(paths, args.date)
    except (FlyerError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
