# Changelog

## Unreleased

- **New patch notes:** at every start (and with each automatic update) the app reads the list of GGG's official Patch Notes forum board and shows new posts in a banner with a link until you mark them as read. A post for a newer patch than the one the crafting rules were checked for adds a warning (`knowledge/patchnotes.py`, `POST /api/patch-notes/seen`, status field `patch_notes`).
- **Farming strategies:** 7 more ideas (Fate bosses, rarity mapping, Shaped Region Threads, Essences by map colour, Heist, Deified bosses, Viridian jewel rolling), each with its source and profit as a dated report or "no numbers given". "Save as my strategy" copies an idea into the form so you can add the atlas tree.
- **Favourite atlas trees:** star a saved strategy; favourites appear at the top of the Strategies tab with "Open and follow" (`006_strategy_favourite.sql`, `PUT /api/strategies/{id}/favourite`). Your own profit shows per hour in chaos and divines with its date.
- **Where the knowledge comes from** (Overview): GGG patch notes = confirmed, PoEDB = reference, guides = player-written; Craft of Exile and the PoeFriend recombinator guide are marked "check for 3.30 first".
- Guide library: Vascor's 3.30 Viridian jewel Harvest life reforge (simulatable) and Ghastly Eye notes.
- **Expedition artifacts** (Burial Medallion, Astragali, Exotic Coinage, Scrap Metal) are now fetched from poe.ninja with the other prices, with their pictures (Gwennen's 3.30 crafts are paid with artifacts).
- A screenshot of a guide suggests its craft steps at once, to check before saving.
- **Remembers your settings:** last tab, window size, position and maximised state (restored by `scripts/start.ps1`), appearance (dark, light or like Windows) and language (`GET/POST /api/ui`).
- **German:** the whole app can be switched to German (Settings). Game names (items, mods, currencies, league mechanics) stay English so they match the English game client (`knowledge/i18n_de.json`, `GET /api/i18n/de`).
- **Game pictures** for item groups and classes, taken from each base's picture path in the game data and served by the game's own image server; a plain gold diamond when a picture is missing.
- **Craft guide:** a saved recipe becomes a checklist with action, currency, expected result and decision points ("stop as soon as it appears", "check, else go back to step N"); ticks are saved (`PUT /api/recipes/{id}/progress`). Saving an opened recipe now changes it instead of adding a copy.
- **Sources on a recipe:** screenshots (stored in `data/recipe_pictures/`, never uploaded), links and own notes. A screenshot of an item is read with Windows' built-in text recognition into base, item level and wanted mods; lines the app is not sure about are marked for checking (`POST /api/recipes/pictures`, `POST /api/screen/read`).
- **Simulator:** each result says whether it is reliable (exact chance from the game's mod weights) or an estimate (simulated, with assumptions), shows the cost per try, the game data version, the patch the rules were checked for and the price league.
- **Live overlay:** with "Watch the screen" ticked it reads the item text around the mouse every 2 seconds while Path of Exile is the active window, compares it with the goal, flashes and (optionally) beeps when a wanted mod appears, and asks ✓/✗ for lines it is not sure about (`POST /api/overlay/screen`). It only looks; it never sends keys or clicks.

- **App symbol:** a hammer and anvil on a medallion in the game's style (own drawing, not the official logo), shown in the app window (`/icon.svg`) and available for the desktop shortcut (`scripts/icon.ico`).
- **The whole "og itemcraft" spreadsheet with its pictures** opens inside the app (Recipes tab): all 47 tabs, offline after the first save, with a button for the newest version (`GET/POST /api/sheet`, `GET /api/sheet/image/{name}`). The file stays in `data/` on this PC and is not in the repository.
- Each of the 42 spreadsheet crafts lists the modifiers of the finished item, read from its picture, and the search finds them.
- Fix: the act route files were missing from the package list in `pyproject.toml`.
- **Crafting handbook** (Recipes tab): 26 entries on orbs, beasts, fractured bases, Eldritch implicits and the Genesis Tree, from the general tabs of the "og itemcraft" spreadsheet, corrected for 3.30, with today's prices.
- The 42 spreadsheet crafts now have their shopping searches and, where given, stash search texts with a copy button.
- **All Crafts** has symbols for craft and item types, currency pictures, prefix/suffix colours, and where each of the 782 bench crafts is unlocked; new: 18 map crafts and links to 14 game mechanics.
- Fix: the bench craft "All sockets white" was listed as "one white socket"; the socket colour and reroll crafts have their real wording.
- **The app is now called PoE1 Companion** in the browser: new colours, own symbols, and the game's currency pictures (loaded from the official image server).
- `start.ps1` opens the app in its own window (Edge app mode) instead of a browser tab.
- **Craft tab** (was Mod Pool): pick an item and click currencies, essences, fossils, Harvest, beast, influence, Eldritch and bench crafts on it; undo, edit by hand, repeat until N wanted mods are there. Simulation only.
- **Strategies tab:** atlas tree planner with official links, saved strategies (`strategies` table, `GET/POST /api/strategies`, `DELETE /api/strategies/{id}`), starter texts, Thread and Uber fragment prices, and a checklist for acts 1 to 10 (`knowledge/atlas.py`, `knowledge/act_route.py`, `knowledge/strategies.json`).
- **Recipes tab:** the 42 crafts of the "og itemcraft" spreadsheet sorted by whether they still work in 3.30 (27 yes, 10 with changes, 3 no, 2 unconfirmed), 14 beginner links, 4 more recipes to simulate (49). The sections fold.
- Cluster jewels are simulated. All Craft of Exile pools that can be compared now match.
- **Corrections:** bases with their own affix limits (Focused, Simplex, Cogwork, Ratcheting, ...) or forbidden mods (breach rings, kinetic wands) follow them; Ghostflame Blade and three rods had wrong pools; influence Exalted Orbs are refused on items with Eldritch implicits.
- Fixes found while testing: changing a saved strategy crashed; saving after switching the category overwrote the earlier strategy; the atlas link got "not found" on pathofexile.com; Recipes and Simulator were too wide on a phone; white scrollbars.

- Fix: the browser opened before the app was ready ("connection failed"). `start.ps1` now waits until it answers; starting it twice just opens the page.
- Route Planner: lists player recipes for similar items (library and saved) and simulates their steps on your base and wanted mods, ranked with the app's own routes.
- All Crafts tab (was Coverage): `knowledge/catalogue.py`, `craft_catalogue.json`, `GET /api/catalogue`. All 782 bench options, essences, fossils, currency, 73 Harvest crafts, 78 beast recipes, the 10 runes (without recipes), each priced where possible and marked simulated or not.
- Automatic updates of game data and prices at start and every 6 hours (`POST /api/updates/run` replaces `/api/updates/check`).
- Fix: the Simulator tab's Run button did nothing (a leftover variable from the recipe editor).
- Overlay (`poeci/overlay.py`, `engine/advisor.py`, `/api/overlay`): an always-on-top window that starts with the app, shows itself while Path of Exile is open, lists the wanted rolls, and after Ctrl+Alt+C shows hits, misses, open affixes and the next recipe step. It never sends input to the game.
- Guide library: 45 recipes to simulate (was 10) and 16 written summaries (was 7), from Maxroll, Exiled Bench and pohx; 12 more pohx links.
- Recipes can start from a fractured base (`ModType:tier:fractured`) and wait for or check item states (`suffixes full`, `open prefix`, `suffixes locked`, ...).
- Rules for how mechanics affect each other (`knowledge/interactions.json`, `GET /api/mechanics`).
- Partial locks (1/2 mods) are modelled, offered on the bench, and have their own planner route.
- **Corrections:** essences and fossils are refused on items with a meta-modifier (the engine wrongly rerolled through locks); Wild Bristle Matron adds a random meta-modifier, not a chosen one; Screaming essences reforge rares; Divine Orbs keep locked values; Harvest swaps no longer change locked or fractured mods; Lynx/Wolf only add when the other side is fully locked. The earlier cost for pohx's Elder RF helmet was too low because of the Matron error.
- Alteration odds match three published Craft of Exile averages within 1% (new tests).

- Route Planner (`engine/planner.py`, `POST /api/plan`, *Route Planner* tab): ranks Chaos spam, Essence spam (strongest essence per wanted mod) and Alteration → Regal → Exalt by expected cost (Wald's identity over independent tries), with an optional final bench craft priced from the bench data. Unhit targets report a 95% minimum. Item Analyzer has a *Plan routes for this item* button.
- poe.ninja adapter moved to the live `/poe1/api/economy/...` endpoints (the old ones return 404); an unknown league is reported instead of silently saving nothing.
- ROI: trade-site search links with the wanted mods pre-filled (`market/trade.py`; stat ids from the public static list `/api/trade/data/stats`, cached per game version), sale price entry, profit/ROI per route, and an ROI board of saved crafts (`saved_plans` table, `GET/POST /api/plans`, `DELETE /api/plans/{key}`).
- Path of Building import (`parsing/pob.py`, `POST /api/pob`): equipped items of the active item set, converted to Ctrl+C text; hybrid lines are paired in either order.
- Item Analyzer: bench crafts that fit the item now (validated by the bench action, priced), and *Find similar on trade* (`POST /api/items/trade_link`).
- Planner: experimental fossil-spam routes; Resonator prices fetched by default.
- Trade links: minimum Elemental DPS for weapon fire/cold/lightning mods.
- Royale event mods excluded from rollable affixes (poedb: "Royale Modifiers").
- Speed: mod pools cached (~2.8x faster Chaos simulation on a bow, ~1.9x on a ring).
- Fix (found by the new stress test): the shared SQLite connection crashed under concurrent requests; it is now locked.
- `scripts/stress_test.py`.
- Route Planner: *Copy for Reddit* button per route (markdown with readable target mods, steps, cost, alternatives and data sources). Plan response now includes readable wanted-mod texts (`worst_accepted_mods`, shared with the trade links).
- Fix: a broken regular expression in the page script (bench-craft list) stopped every tab from working; `test_web.py` now checks the page script with `node --check`.
- Craft Ideas tab: `knowledge/craft_ideas.json` (11 starter targets, validated against the game data), `GET /api/ideas`, `budget_s` option on `POST /api/plan` (0.2–3 s per route).
- Verification: `scripts/compare_craftofexile.py` compares our mod pools with Craft of Exile's data tier by tier. 10 bases × item level 30/68/86: 29/30 identical; the wand mana-leech difference is explained (our value follows the game file's generation weight). New registry entry `pool.spawn_weights` = implemented_verified (first verified mechanic); reference test added.
- 3.30 mechanics research (docs/MECHANICS_3_30.md): full 3.30.0 patch notes, game data, poedb Harvest (73 crafts) and Bestiary (78 recipes) lists; registry updated with sources (partial locks are new bench crafts; Harvest, beastcrafting, recombinators, double corruption exist; Gwennen data unpublished).
- Multi-step recipes (`engine/recipe.py`): steps with repeat-until, check, restart or goto, and the real cost of every action (currency, essences, fossils + resonators, bench data, lifeforce, beasts).
- New experimental actions: Harvest tag reforge, Harvest add/remove (`knowledge/harvest_crafts.json`), Farric Lynx/Wolf beastcrafts. Simulator gets a Harvest tag field and now prices every action type.
- Planner: Harvest tag-reforge routes and the multi-step "Lock prefixes/suffixes, scour, exalt" route. Fix found while building it: partial locks share the mod group of the full lock, so the lock is now selected by mod type.
- Beast prices fetched by default.
- Fracturing Orb (experimental; poedb rule), Harvest element swaps (same tier number) and Harvest "more likely the same modifier types" (×90 from an outdated report, flagged in assumptions.json). Recipe conditions gain `min_mods` and `fractured`.
- Planner: "Fracture, then Chaos" route (fracture the hardest wanted mod, restart on a wrong fracture). Simulator: Harvest swap field.
- Fix: an action called without its required parameters (e.g. an essence without a name) crashed with HTTP 500; the engine now answers "missing …".
- Recipes tab: paste a Reddit post or guide → suggested steps (`parsing/recipe_text.py`), step editor (repeat once / until all wanted / until chosen mods, bench-craft picker), **Simulate and compare** against the app's best route, saved-recipe library filterable by base (`saved_recipes`, `/api/recipes*`, `/api/bench_options`).
- Idea collector: items from the Item Analyzer (with the price seen) or the PoB import become craft ideas, grouped under 10 / 10–100 / over 100 divine with planned cost and profit (`saved_ideas`, `/api/ideas/collect`, `/api/ideas/collected*`).
- Recipe validation names the step and the missing detail; partial locks are not offered in the bench picker; readable step descriptions.
- Fix: a regex word boundary (``) had been written as a hidden backspace character; new test scans all code for control characters.
- docs/RESOURCES.md: crafting knowledge sources ranked by reliability, what each gives, what the app uses, open questions.
- Craft of Exile comparison extended to the six influence pools: 62 of 64 cases identical (the 2 differences are a Craft of Exile wand generation-weight quirk).
- Fix: Essences and Fossils no longer keep mods protected by "Prefixes/Suffixes cannot be changed" (they ignore locks; fractured mods still stay), per Maxroll's crafting resources.
- Influence Exalted Orbs (Shaper's, Elder's, Crusader's, Hunter's, Redeemer's, Warlord's): add the influence and one of its mods (experimental).
- Eldritch: Embers/Ichors (tiers 1–4), dominance by tier, Eldritch Exalted Orb and Eldritch Annulment on the dominant side; items carry their Exarch/Eater implicit and the parser recognises them on pasted items (experimental).
- Item Analyzer lists every action: usable now, usable once you pick an option (tested with every essence, fossil, tag, influence, Eldritch tier, bench craft), not possible (with reason), and mechanics that exist in 3.30 but are not modelled yet. Shows Eldritch implicits and the dominant side.
- Simulator and recipe editor: inputs for influence and Eldritch side/tier.
- Guide library (`knowledge/guides.json`, `GET /api/guides`): Craft of Exile's guide index (52 entries: links, authors, league/patch, tags) plus 10 recipes and 7 summaries paraphrased from the written guides, marked current (3.30) or older. Loaded recipes keep their source link and notes.
- Recipe steps can check mods afterwards and jump back ("if missing: go back to step N"); used by pohx's Elder RF helmet loop (Matron lock + Harvest reforge life).
- Wild Bristle Matron beastcraft (add a chosen meta-modifier), sourced from pohx's 3.30 guide.
- Mod Pool redesigned (ideas from Craft of Exile's calculator, own look): influence buttons, include/exclude tag filters, prefix and suffix columns with totals, groups that expand into tiers, numbered wanted mods with Plan routes / Use in Recipes. Plain buttons follow the dark theme.
- 77 automated tests.

## 0.1.0 (2026-11-26): Milestone 1

- Phase 0 research report, architecture, schema, roadmap.
- Versioned game-data importer (RePoE, game client 3.30.0.4.3).
- Rules engine: exact mod pools, tiers, influence tags, metamods (multimod, cannot roll attack/caster, prefix/suffix lock), 14 actions.
- Simulator: seeded Monte Carlo with Wilson intervals and percentiles; exact single-step probabilities.
- Clipboard parser for Ctrl+C and Ctrl+Alt+C.
- Crafting coverage registry (44 mechanics) and patch gate.
- poe.ninja adapter (cached), manual price overrides, SQLite with migrations.
- Local web UI: Overview, Mod Pool, Item Analyzer, Simulator, Coverage, Settings.
- 31 automated tests.
