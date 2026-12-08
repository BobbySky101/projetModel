"""One-off test: can a local vision model read Metro's flyer PDF?

Extracts the page JPEGs from the PDF (each page is one image), cuts a page into
overlapping tiles, asks Ollama for deals as JSON, checks the numbers in code,
and scores against a hand-made answer key.

Usage:
  python tools/flyer/vision_eval.py --pdf FLYER.pdf --page 1 --key KEY.csv \
      --model qwen3.5:4b --prompt v1 --out RUN_DIR
"""

import argparse
import base64
import csv
import io
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests
from PIL import Image

LB_PER_KG = 2.20462

PROMPTS = {
    "v1": """You read one piece of a French-Canadian grocery flyer.
List every product deal whose big price is fully visible in this image.
Copy the numbers exactly as printed. Do not guess.
Rules:
- price: the big deal price in dollars. "99¢" is 0.99. A big "6" followed by small "99" is 6.99.
- If both "prix membre" and "prix spécial" are shown, price is the "prix spécial" and member_price is the "prix membre".
- Multi-buy like "2/6$": price 6.00 and for_qty 2. Otherwise for_qty 1.
- "/lb" after the price: size 1 and unit "lb".
- size and unit: the package size from the small print (g, kg, ml, l, lb, un). Leave empty if a range or several sizes.
- regular_price: the "reg." value, only when it is a single number.
- price_per_kg: the printed "/kg" value, if any.
- valid_note: any limit such as "3 jours seulement".
- Skip a deal if its name or price is cut off at the edge of the image.""",
}

PROMPTS["v2"] = PROMPTS["v1"] + """
Read carefully:
- Each deal has ONE big price in a large font. The small print under the name holds the size, "reg." (regular price) and "/kg" values; those are never the deal price.
- A "$ de rabais" or "points" badge is not a price; skip it.
- Fill size, unit, regular_price and price_per_kg from the small print whenever it is legible.
- Return each product once, even if several flavours are shown."""

PROMPTS["v3"] = PROMPTS["v2"] + """
- "prix membre" (members only) is never the price. When it appears, the price is the "prix spécial" next to it; put the "prix membre" in member_price.
- Only report a price if you can see which product it belongs to. If the product is cut off at the image edge, skip it."""

SCHEMA = {
    "type": "object",
    "properties": {"deals": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "item": {"type": "string"},
            "price": {"type": "number"},
            "for_qty": {"type": "integer"},
            "size": {"type": ["number", "null"]},
            "unit": {"type": ["string", "null"]},
            "regular_price": {"type": ["number", "null"]},
            "member_price": {"type": ["number", "null"]},
            "price_per_kg": {"type": ["number", "null"]},
            "valid_note": {"type": ["string", "null"]},
            "confidence": {"type": "string", "enum": ["high", "low"]},
        },
        "required": ["item", "price", "for_qty", "confidence"],
    }}},
    "required": ["deals"],
}


def ollama_host():
    host = os.environ.get("OLLAMA_HOST")
    env = Path(__file__).resolve().parents[2] / ".env"
    if not host and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("OLLAMA_HOST="):
                host = line.split("=", 1)[1].strip().strip('"')
    return (host or "http://127.0.0.1:11434").rstrip("/")


def pdf_pages(path):
    """Return the JPEG bytes of each image in the PDF, in file order."""
    data = Path(path).read_bytes()
    pages = []
    for m in re.finditer(rb"/Subtype\s*/Image", data):
        start = data.rfind(b" obj", 0, m.start())
        stream = data.find(b"stream", m.start())
        length = int(re.search(rb"/Length (\d+)(?! \d+ R)", data[start:stream]).group(1))
        p = stream + 6
        p += 2 if data[p:p + 2] == b"\r\n" else 1
        pages.append(data[p:p + length])
    return pages


def tiles(img, cols=3, rows=4, overlap=0.25, max_side=None):
    w, h = img.size
    tw, th = int(w / (cols - (cols - 1) * overlap)), int(h / (rows - (rows - 1) * overlap))
    for r in range(rows):
        for c in range(cols):
            x, y = int(c * tw * (1 - overlap)), int(r * th * (1 - overlap))
            box = (x, y, min(x + tw, w), min(y + th, h))
            t = img.crop(box)
            if max_side:
                t.thumbnail((max_side, max_side), Image.LANCZOS)
            yield f"r{r}c{c}", box, t


def ask(host, model, prompt, tile, num_ctx, presence_penalty=None):
    buf = io.BytesIO()
    tile.save(buf, "JPEG", quality=90)
    body = {"model": model, "stream": False, "think": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_ctx": num_ctx,
                        **({} if presence_penalty is None else {"presence_penalty": presence_penalty})},
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": "List the deals in this image as JSON.",
                          "images": [base64.b64encode(buf.getvalue()).decode()]}]}
    t0 = time.time()
    r = requests.post(f"{host}/api/chat", json=body, timeout=600)
    r.raise_for_status()
    text = r.json()["message"]["content"]
    return text, time.time() - t0


def fold(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower())


def num(v):
    try:
        return round(float(str(v).replace(",", ".")), 2) if v not in (None, "") else None
    except ValueError:
        return None


def flags(d):
    out = []
    price, qty = num(d.get("price")), d.get("for_qty") or 1
    if price is None or not 0.25 <= price <= 100:
        out.append("price out of range")
    ppk = num(d.get("price_per_kg"))
    if price and fold(d.get("unit")) == "lb" and ppk and abs(price * LB_PER_KG - ppk) > 0.06:
        out.append(f"per-lb {price} does not match per-kg {ppk}")
    reg = num(d.get("regular_price"))
    if price and reg is not None and reg <= price / qty:
        out.append("regular not above deal")
    if d.get("conflicts"):
        out.append("other tile disagrees: " + ", ".join(d["conflicts"]))
    if d.get("confidence") == "low":
        out.append("model said low confidence")
    return out


def add_conflicts(deals):
    """Without the key: the same product read with different prices in two tiles."""
    from difflib import SequenceMatcher
    for i, a in enumerate(deals):
        for b in deals[i + 1:]:
            if a["tile"] != b["tile"] and num(a["price"]) != num(b["price"]) and                     SequenceMatcher(None, fold(a["item"]), fold(b["item"])).ratio() > 0.6:
                for d, o in ((a, b), (b, a)):
                    d.setdefault("conflicts", []).append(f"{o['tile']} read {o['price']}")


def score(deals, key_path):
    key = list(csv.DictReader(open(key_path, encoding="utf-8")))
    used, results = set(), []
    for k in key:
        words = [fold(w) for w in k["match"].split("|")]
        cands = [i for i, d in enumerate(deals) if any(w in fold(d["item"]) for w in words)]
        used.update(cands)
        skip = k["item"].startswith("SKIP")
        res = {"key": k["item"], "found": bool(cands), "skip": skip}
        if skip:
            res["ok"] = not cands
            results.append(res)
            continue
        if not cands:
            results.append(res)
            continue
        prices = sorted({num(deals[i]["price"]) for i in cands})
        good = {num(k["price"]), num(k["alt_price"])} - {None}
        best = next((i for i in cands if num(deals[i]["price"]) in good), cands[0])
        d = deals[best]
        f = flags(d) + (["tiles disagree on price: " + ", ".join(map(str, prices))] if len(prices) > 1 else [])
        res.update(price=num(d["price"]), price_ok=num(d["price"]) in good, flags=f,
                   bad_rows=[(deals[i]["tile"], num(deals[i]["price"]), bool(flags(deals[i])))
                             for i in cands if num(deals[i]["price"]) not in good])
        wrong = []
        for field in ("for_qty", "size", "unit", "regular_price", "member_price"):
            if not k[field]:
                continue
            want, got = k[field], d.get(field)
            if field == "unit":
                same = fold(want) == fold(got)
            elif field == "for_qty":
                same = int(want) == int(got or 1) or num(d["price"]) == num(k["alt_price"])
            else:
                same = num(want) == num(got)
            if not same:
                wrong.append(f"{field}: want {want}, got {got}")
        res["field_errors"] = wrong
        results.append(res)
    extras = [deals[i] for i in range(len(deals)) if i not in used]
    return results, extras


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--page", type=int, required=True, help="1-based image number in the PDF")
    ap.add_argument("--key", required=True)
    ap.add_argument("--model", default="qwen3.5:4b")
    ap.add_argument("--prompt", default="v1", choices=sorted(PROMPTS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--num-ctx", type=int, default=16384)
    ap.add_argument("--presence-penalty", type=float, help="default: the model's own setting")
    args = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(io.BytesIO(pdf_pages(args.pdf)[args.page - 1])).convert("RGB")
    host, deals, times = ollama_host(), [], []
    for name, box, tile in tiles(img):
        tile.save(out / f"{name}.jpg", quality=85)
        try:
            text, secs = ask(host, args.model, PROMPTS[args.prompt], tile, args.num_ctx, args.presence_penalty)
        except requests.RequestException as e:
            print(f"{name}: request failed: {e}")
            continue
        (out / f"{name}.json").write_text(text, encoding="utf-8")
        times.append(secs)
        try:
            found = json.loads(text)["deals"]
        except (ValueError, KeyError, TypeError):
            print(f"{name}: not valid JSON")
            continue
        for d in found:
            d["tile"] = name
        deals += found
        print(f"{name}: {len(found)} deals in {secs:.1f}s", flush=True)

    add_conflicts(deals)
    results, extras = score(deals, args.key)
    (out / "deals.json").write_text(json.dumps(deals, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "score.json").write_text(json.dumps({"results": results, "extras": extras},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{args.model} prompt {args.prompt}, page {args.page}: "
          f"{len(times)} tiles, {sum(times):.0f}s total, {len(deals)} raw rows\n")
    wrong_unflagged = 0
    bad = [(r["key"], *b) for r in results if r.get("bad_rows") for b in r["bad_rows"]]
    for r in results:
        if r["skip"]:
            print(f"{'ok ' if r['ok'] else 'BAD'} {r['key']}" + ("" if r["ok"] else " (listed)"))
            continue
        if not r["found"]:
            print(f"MISS {r['key']}")
            continue
        status = "ok " if r["price_ok"] else ("flag" if r["flags"] else "WRONG")
        wrong_unflagged += status == "WRONG"
        print(f"{status:5} {r['key']}: {r['price']}  "
              + "; ".join(r["field_errors"] + r["flags"]))
    print(f"\nBest reading wrong and unflagged: {wrong_unflagged}")
    print(f"Individual rows with a wrong price: {len(bad)} "
          f"({sum(not b[3] for b in bad)} with no row-level flag)")
    for k, tile, price, flagged in bad:
        print(f"   {tile}: {k} read as {price}" + (" (flagged)" if flagged else ""))
    print(f"Rows not matching the key: {len(extras)}")
    for d in extras:
        print(f"   {d['tile']}: {d['item']} {d.get('price')}")


if __name__ == "__main__":
    main()
