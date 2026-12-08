# Metro prices from search results (`tools/flyer/metro_prices.py`)

Reads metro.ca search results for a list of ingredients and writes one dated CSV per run.
Started 2026-12-07. Status: first live run worked on 2026-12-07 (3 terms, 30 rows); prices not yet checked against the site by hand.

## How pages are read

- **Verified (2026-12-07):** a plain HTTP fetch of `https://www.metro.ca/epicerie-en-ligne/recherche`
  gets HTTP 403. The same URL loads in the user's own Chrome, and the product tiles are in the HTML.
- **Verified (2026-12-07):** a Playwright-driven Chrome also gets HTTP 403 on the first search.
  Working around bot detection (stealth flags, faked fingerprints) is not something this project does,
  so the Playwright version was removed.
- **Current route:** the script opens each search as a normal tab in the user's own Chrome. A small
  extension (`tools/flyer/chrome-extension/`) sends the store name and the product tiles back to the
  script on `127.0.0.1`, then closes the tab. The extension acts only on search URLs that carry the
  script's `#metro-prices` fragment and a per-run token; the fragment is never sent to Metro.
  It sends no cookies or account data. **Verified (2026-12-07):** a 3-term run wrote 30 rows.

## One-time setup (about 2 minutes)

1. In Chrome, open `chrome://extensions` and turn on **Developer mode** (top right).
2. Click **Load unpacked** and choose the folder `tools/flyer/chrome-extension` in the repo.
3. On metro.ca, check that your store is selected (header, "Changer de magasin").

If you edit the extension files, click the reload icon on its card in `chrome://extensions`.

## Use

```powershell
python tools/flyer/metro_prices.py collect --max-terms 3   # first test: watch the tabs open and close
python tools/flyer/metro_prices.py collect                 # weekly, after the flyer changes (Thursday)
python tools/flyer/metro_prices.py collect --mealie        # add Mealie's food names (tunnel + MEALIE_TOKEN)
python tools/flyer/metro_prices.py collect --dry-run       # list the terms and URLs only
```

Keep Chrome open. Each tab opens, sends its page and closes itself; a tab that stays open shows a
page the script did not accept. Ctrl+C stops the run and keeps what was collected.

Edit the terms in `tools/flyer/ingredients.txt`. Output goes to
`tools/flyer/data/metro-prices-YYYY-MM-DD.csv`, with the first 10 results per term (`--limit`).

Each run first reads the first 5 pages of Metro's flyer listing (`--flyer-pages`, 0 turns it off).
Those rows have `term = circulaire`, their page number in `page`, and keep every item on the page
(about 54 per page). The listing has 37 pages in all (seen 2026-12-07), in Metro's "relevance" order.

After an update to the extension (version 1.1 added the flyer pages), click the reload icon on its
card in `chrome://extensions`.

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
| Flyer listing | `/epicerie-en-ligne/circulaire`, then `/circulaire-page-N`, with `?sortOrder=relevance&filter=:relevance:deal:Circulaire et promotions`; same tiles |
| No results | Only the delivery-pass tile (category `PL01`), which also leads every other search |

## CSV columns

`price` is what everyone pays now. `regular_price` is the price outside the promotion. `sale_price` is
filled only during a promotion. `member_price` is the Moi price. `unit_price`/`unit_basis` go with
`price`, not with the member price. `approx = yes` marks "env." prices on weighted items.
On weighted sale items Metro shows the regular price per kg, not per item: it goes in
`regular_unit_price`, and `regular_price` stays empty (warning "regular price only per kg").
A price that can't be read is left empty and explained in `warnings`, never guessed.

## Guard rails

Metro's terms on automated reading are unclear. You start each run; it uses your own browser and
session, opens one tab at a time 5–10 s apart, searches at most 60 terms (`--max-terms`), reads one page
per term, and stops on a challenge page, a missing store, a change of store, or no page within 45 s.
It writes what it collected before stopping. If Metro blocks this route too, stop: no workarounds.
