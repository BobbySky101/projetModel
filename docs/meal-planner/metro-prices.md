# Metro prices from search results (`tools/flyer/metro_prices.py`)

Reads metro.ca search results for a list of ingredients and writes one dated CSV per run.
Started 2026-12-07. Status: offline tests pass; **live run not yet verified**.

## Why a real browser

- **Verified (2026-12-07):** a plain HTTP fetch of `https://www.metro.ca/epicerie-en-ligne/recherche`
  gets HTTP 403. The same URL loads in Chrome, and the product tiles are in the HTML the server sends.
- **Unverified:** whether Playwright's Chrome window passes the same check. The first live run tells.

## Use

```powershell
python tools/flyer/metro_prices.py setup                 # once: choose your store, close the window
python tools/flyer/metro_prices.py run --max-terms 3     # first supervised test
python tools/flyer/metro_prices.py run                   # weekly, after the flyer changes (Thursday)
python tools/flyer/metro_prices.py run --mealie          # add Mealie's food names (tunnel + MEALIE_TOKEN)
python tools/flyer/metro_prices.py run --dry-run         # list the terms and URLs only
```

Edit the terms in `tools/flyer/ingredients.txt`. Output goes to
`tools/flyer/data/metro-prices-YYYY-MM-DD.csv`, with the first 10 results per term (`--limit`).

## What the page contains (verified 2026-12-07)

| Item | Where |
|---|---|
| Search URL | `/epicerie-en-ligne/recherche?filter=TERM` |
| Product | `.default-product-tile` with `data-product-code`, `-name`, `-brand`, `-category`, `-category-id`, `data-is-weighted`, `data-promotion-type` |
| Name, size | `.head__title`, `.head__unit-details` |
| Shelf price | `.pricing__sale-price` with no extra class (no promotion), or `.pricing__sale-price.promo-price` |
| Regular price | `.pricing__before-price` (only shown during a promotion) |
| Member (Moi) price | `.pricing__sale-price.member-price` |
| Unit price | `.pricing__secondary-price` (same modifiers); weighted items list per kg, then per lb |
| Store | `.cartStoreInfo` in the header |
| No results | Only the delivery-pass tile (category `PL01`), which also leads every other search |

## CSV columns

`price` is what everyone pays now. `regular_price` is the price outside the promotion. `sale_price` is
filled only during a promotion. `member_price` is the Moi price. `unit_price`/`unit_basis` go with
`price`, not with the member price. `approx = yes` marks "env." prices on weighted items.
A price that can't be read is left empty and explained in `warnings`, never guessed.

## Guard rails

Metro's terms on automated reading are unclear. The run is supervised, waits 5–10 s between searches,
searches at most 60 terms (`--max-terms`), reads one page per term, and stops on HTTP 403/429, a
challenge page, a missing store, or a change of store. It writes what it collected before stopping.
