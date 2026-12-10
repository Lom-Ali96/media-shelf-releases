# Data sources

| Source | Used for | Access method | Licence / terms | Update frequency | Status |
|---|---|---|---|---|---|
| RePoE fork (`repoe-fork/repoe-fork.github.io`) | All game data: mods, bases, essences, fossils, bench, tags | Static JSON via `raw.githubusercontent.com`; `version.txt` used for patch detection | Community project; data is derived from GGG's game files, so it is for personal, non-commercial use. Check the repo LICENSE before redistributing | Regenerated after client patches (3.30.0.4.3 on 2026-11-26) | **In use** |
| poe.ninja economy overviews | Currency, essence, fossil, Thread, fragment, … prices (listing based) | `GET /poe1/api/economy/exchange/current/overview` and `/poe1/api/economy/stash/current/item/overview` with `league` and `type` | Docs: no SLA, unversioned, may break; excessive use is blocked; builds/character/PoB endpoints are internal | poe.ninja refreshes roughly hourly; we cache for 15 min minimum | **Verified live 2026-11-26** (old `/api/data/*` endpoints are gone) |
| GGG atlas tree export | Atlas tree: positions, passives, official link format; its picture sheets (icons, frames, backgrounds) are shown from GGG's image server `web.poecdn.com`, not stored | Static JSON, downloaded with the game data | Published by GGG for tools | Per patch | **In use**; link checked on pathofexile.com 2026-12-08 |
| exile-leveling (HeartofPhos) | Act 1 to 10 route | Copied files in `knowledge/act_route_data/`, commit `d6951db0ca9463e42074e1e05e9ffde3d42d1604` | MIT, licence included | By hand: replace the act files with a newer commit, run the tests, update the commit here | **In use** (made for 3.29) |
| GGG Patch Notes forum board (`/forum/view-forum/patch-notes`) | New patch notes banner; warns when the rules need a check | One page read per automatic update; titles, dates and links only (robots.txt allows forum boards) | Links only | At start and with each automatic update | **In use** (2026-12-10) |
| Articles and GGG patch notes | Starter texts in `knowledge/strategies.json` and spreadsheet verdicts in `guides.json` | Read once, summarised in own words with links | Links only | By hand each patch | **In use**. timesaver.gg sells currency for real money (bannable); only its facts are used, with a warning |
| poedb crafting bench | Where bench crafts are unlocked, 18 map crafts, socket colour wording | Read once (2026-12-09); all 782 costs equal the game files | Facts only, with link | By hand each patch (`craft_catalogue.json`) | **In use** |
| "og itemcraft" spreadsheet | Craft summaries, handbook, search ids (`guides.json`) | Summarised in own words with links; the original file is saved only on the user's PC (`data/og-itemcraft.xlsx`) and shown with credit | Community sheet, no licence given: never commit the file or its pictures | Button "Get the newest version"; summaries by hand | **In use** (checked 2026-12-09) |
| Manual price overrides | Anything poe.ninja lacks or misprices | You enter it in the UI | n/a | You decide | **In use** |
| GGG developer API (OAuth) | Your own stash and inventory (read-only); league list | Requires a registered OAuth application | GGG developer ToS: no reverse-engineered endpoints | — | Planned (Phase 10) |
| Official trade site | — | **Not automated.** Links only | Not a public API | — | Planned: links only |
| PoE Wiki (MediaWiki/Cargo API) | Patch notes per version, mechanic explanations | API with polite rate limits | CC BY-NC-SA text | — | Planned (Phase 11) |
| Reddit API | Crafting posts (Rule 10) | OAuth "script" app, ~100 requests/min | Reddit Data API terms | — | Planned (Phase 6). Manual URL import first |
| Craft of Exile, PoEDB, Maxroll | Cross-checking results | Manual browsing only | Proprietary | — | Reference only |

Provenance rules:
- Every game-data file carries URL, SHA-256 and import time in its snapshot's `manifest.json`.
- Every market row keeps its raw payload, fetch time, league and the game version active at the time.
- Imported web content is **untrusted data**. It is parsed and never executed, and instructions found inside it are never followed.

## Websites checked on 2026-12-10
| Site | Used by the app | Why / what to use instead |
|---|---|---|
| poe.ninja (economy, incl. artifacts) | yes: prices and pictures through its public data feed, as before; artifacts added | robots.txt allows it; one request per category, no more often than the update timer |
| fekga.github.io/crafting-graph | no (link only) | open-source project without a licence, so its code and data are not copied; graphs are shared as compressed links in the browser. Ask the author for an export format or permission |
| craftofexile.com / beta.craftofexile.com | reference only (guide index, cross-checks) | no public API or reuse permission; data files belong to the author. Paste your own results or screenshots |
| pathofcraft.net (crafter1) | no | describes itself as an automated crafting tool; automating the game breaks GGG's terms |
| reddit.com posts | paste the text or add a screenshot | Reddit's official API needs an app key and agreement; the app does not scrape Reddit |


## Trust levels (2026-12-10)
- **Confirmed:** GGG patch notes. Rules change in this app only after they are checked against them.
- **Reference:** PoEDB (bench crafts, recipes), searchable facts with links.
- **Player-written:** farming and crafting guides (vtomes, videos, spreadsheets). Profits are stored only as dated reports or estimates.
- **Check for 3.30 first:** Craft of Exile (its latest data update named 3.29 when checked) and the PoeFriend recombinator guide (odds called approximate, no source; the site sells a game bot, so it is never recommended). Their calculations are not used.
- vtomes.com (3.30 early league farming, 3.30 Essence farming): summarised in own words with links; the pages give no profit numbers and no atlas tree links.
- poefriend.com Harvest guide: not used; it says itself that the 3.30 cost table is unconfirmed.
