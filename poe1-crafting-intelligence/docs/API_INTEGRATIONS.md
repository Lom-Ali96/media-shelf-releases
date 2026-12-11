# API integrations

## poe.ninja (implemented, verified live 2026-11-26)

`backend/poeci/market/poeninja.py`

- The old `/api/data/currencyoverview` and `/api/data/itemoverview` endpoints now return 404.
- Endpoints (as used by poe.ninja's own site on 2026-11-26):
  - `/poe1/api/economy/exchange/current/overview?league=<L>&type=Currency|Fragment|Essence|Fossil|Resonator|Oil|DeliriumOrb`;
  - `/poe1/api/economy/stash/current/item/overview?league=<L>&type=Beast|BaseType|ClusterJewel|Unique*`.
- League names are poe.ninja's short names, e.g. `Covens` (not "Covens of Umbra"); the list is at `/poe1/api/data/index-state` → `economyLeagues[].name`. An unknown league returns HTTP 200 with empty lists, so an empty result is reported as an error.
- Fields read:
  - exchange: `core.primary` (must be `chaos`), `core.rates.divine`, `lines[].id` + `primaryValue`, names from `items[].id` → `name`. No listing count is given (only trade volume), so `listing_count` is empty;
  - stash item: `name`, `chaosValue`, `divineValue`, `listingCount`, `variant`, `levelRequired`.
- Politeness:
  - one request at a time (process lock);
  - at most one fetch per (league, category) per `POECI_MARKET_CACHE_SECONDS` (default 900);
  - HTTP 429 handling;
  - an honest User-Agent with no personal data.
- Schema drift: unexpected shapes raise `MarketError` and are shown in the UI; cached data stays usable.
- **First-run check on your PC:** Settings → Update game data and prices now. If a category errors, copy the error text into an issue or chat so the adapter can be adjusted. poe.ninja docs say "breaking changes can happen without notice".
- Scarab categories were removed from the adapter because Scarabs were removed in 3.30.

## Official trade site (links only)

`backend/poeci/market/trade.py`

- The app **never** runs trade searches, reads listings or prices, or logs in. It only builds a URL `https://www.pathofexile.com/trade/search/<league>?q=<query JSON>` that you open in your own browser.
- To pre-fill mod filters it downloads the public static stat list `/api/trade/data/stats` (≈2 MB) once and caches it in `data/trade_stats.json`; it downloads it again only when the imported game data version changes. Approved by the user on 2026-11-26.
- Mapping: the mod text of the *worst accepted tier* with numbers replaced by `#` is matched to the `explicit` group; mods with a `local_` stat prefer the `(Local)` entry; "reduced" is matched as "increased" with a negative maximum. Single-value lines get a minimum; "Adds # to #" lines get none (how the site combines the two values is unverified). Bench mods and mods that can't roll on the base are left out, with a note.
- Trade league ids match poe.ninja's names (`Covens`, checked 2026-11-26).
- Verified by the user on 2026-11-26: the `?q=` link opens with base, rarity and stat filters applied (Covens). If you are not logged in, the login redirect drops the filters: log in first, then click the button again.

## RePoE (implemented, verified)

`backend/poeci/knowledge/importer.py`: `version.txt` plus 8 JSON files. The importer rejects invalid JSON and writes to a `.partial` folder first, so an interrupted download never corrupts the current snapshot.

## Videos and posts for strategies (implemented)

`backend/poeci/knowledge/sources.py`, endpoint `POST /api/sources/fetch`, button *Read it* in the strategy form. **Personal use only, at the user's request (2026-12-11):** YouTube's terms and Reddit's API rules do not allow automated reading; the user accepted that for this personal, never-shared tool. Limits we keep: one link at a time, only when you press the button; no login, no cookies, no getting around a block; nothing is published.

- **YouTube:** the installed `yt-dlp` command reads the video details (title, channel, upload date, description) and the English captions (the author's first, then automatic). The video itself is never downloaded. Without captions, only the details come back.
- **Reddit:** the post's public `.json` address with the app's User-Agent; title, author, date, text and the 8 best comments. In a test on 2026-12-11 Reddit refused it (403) without a login: then paste the post into Notes and press *Check pasted text* (`POST /api/sources/check`).
- The text is then checked by `patch_check.py` (see `docs/STRATEGY_SOURCES.md`). Saved strategies stay in your own database (`data/`, never in Git).

## Planned

- **GGG OAuth:** read-only scopes `account:stashes` and `account:characters` for your own inventory. This needs an app registration approved by GGG. Without it, inventory is entered manually.
- **Trade links:** generated URLs that open the official trade site in your browser with a pre-filled query.
