# Product links live in Mealie food extras and are approved by hand

Each Food's links to Metro Products (product codes), its Staple override and its average weight per item are kept in that Food's `extras` field in Mealie, not in a local database. The user approves every link once, from candidates the `link` command proposes. We keep them in Mealie because the user wants Mealie used as much as possible, and Foods already live there (writes to `extras` verified 2026-12-14). We approve by hand because automatic name rules make silent mistakes ("bouillon de poulet" → chicken), and a local model can later be tested against the approved links. (Decided 2026-12-14.)

## Considered Options

- **Local SQLite or file keyed by Food ID:** what `mvp.md` planned; kept as the fallback if Mealie stops accepting `extras`.
- **Automatic rules or a local model choosing among candidates:** deferred; the hand-approved links become their test set.

## Consequences

- A Mealie backup now holds the price links too, and a Mealie upgrade that changes `extras` would affect them.
- Prices themselves stay out of Mealie: they're read from the latest Price collection file.
