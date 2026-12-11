# PoE1 Companion (PoE1 Crafting Intelligence)

A personal, local assistant for **Path of Exile 1**: crafting, farming, bosses and levelling. It never plays the game for you: it analyses, simulates and explains.

**Current state: milestone 1** (game data 3.30, league *Covens of Umbra*):

- **Versioned game data**, imported from the RePoE export of the game files, with SHA-256 provenance.
- **Craft:** pick a base, see every mod it can roll with tier and *exact* probability, and click currencies, essences, fossils, Harvest, beast, influence, Eldritch and bench crafts on it. Undo, edit by hand, or repeat until enough wanted mods are there. Then *Plan routes* or *Use in Recipes*. The item is shown like the game's tooltip (picture, item level, requirements, base values, implicits with their source (base, Searing Exarch, Eater of Worlds, corrupted), prefixes and suffixes with free slots; Alt shows each modifier's name, tier and tags). *Can this be crafted?* checks the wanted mods against item level, free slots, modifier groups and corruption and lists the methods with the best chance for the next use.
- **Send an item from the game:** hover it in game and press Ctrl+Alt+C. The overlay saves it, the app analyses it by itself (base, item level, mods, crafting routes with chances) and says when the analysis is complete. Its *Help* button shows short instructions.
- **Item Bases:** search every craftable base with requirements, drop level, affix limits, influences and the item level for the best tiers.
- **Item Analyzer:** paste an item (Ctrl+C or Ctrl+Alt+C) to see its mods, tiers and open affixes, which currencies are legal on it, which **bench crafts fit right now** (with cost), and a **Find similar on trade** link.
- **Build Import:** paste a Path of Building code (on poe.ninja: the "Import code for Path of Building" box), choose a saved PoB file, or paste item texts. Leveling and endgame item sets stay apart; you check the items, choose a stage where the build does not name one, and get a crafting plan per item. Saved as a craft project together with the original code.
- **My Notes:** build and farming notes with screenshots, item texts, an atlas tree and links, kept on this PC.
- **Help:** a short in-app guide (Help section), English and German.
- **Route Planner:** pick the mods you want (or click *Plan routes for this item* in the Item Analyzer), set the worst tier you'd accept, optionally finish one mod on the crafting bench. It compares spam methods (Chaos, Essence, Fossil and Harvest, Alteration → Regal → Exalt) with *staged* routes that keep progress: finish the prefixes (or suffixes) first with an essence or Harvest, lock them on the bench, then reroll the other side with Chaos, Harvest or scour + Exalt, using an Annulment when the lock has no room. Every route says what to do after each outcome and is labelled *Realistic estimate*, *Uncertain estimate* or *Not realistic*; realistic ones are ranked first, not-realistic ones are folded away with their minimum cost, and when nothing is realistic the page says so. You can also want an Eldritch implicit. **Copy for Reddit** copies a route (target mods in game text, steps, expected cost, the other methods compared, data sources) as ready-to-post markdown, so you can ask the community whether it is optimal. After a craft, *Log my real result* records what it really cost; later estimates show *Your record* next to them.
- **Guide library:** Craft of Exile's guide index (64 links with author and patch) plus 49 recipes you can load, simulate and compare. The Route Planner lists recipes for similar items and tries their steps on yours; each marked 3.30 or older patch.
- **Strategies:** plan atlas trees (with official links), save farming, boss and levelling strategies with cost and profit, see Thread and Uber fragment prices, and tick off a route through acts 1 to 10. Paste a YouTube or Reddit link to fill in a strategy (optionally written up by a free local AI, see INSTALLATION); each one is checked against today's patch (still works / check / no longer works).
- **Recipes (Reddit / guides):** paste a crafting post; the app suggests the steps (essences, fossils, Harvest, locks, scour, exalt, bench crafts…) in order, you check and edit them, then **Simulate and compare** shows that recipe's cost next to the app's best route for the same target. Save recipes to a library and filter it by base ("which saved crafts exist for this base?").
- **Idea collector:** *Add to craft ideas* in the Item Analyzer (a pasted game/trade item with the price you saw) or *Add as idea* in the Path of Building import. Craft Ideas plans all of them and groups them **under 10 div / 10–100 div / over 100 div** with expected profit.
- **Craft Ideas:** a starter list of 11 common craft targets (editable JSON). One click plans all of them (about 40 s); you check each sale price with its trade link and the profit appears. Saved ideas join the ROI board.
- **Verified mod pools:** the mod pools and weights were cross-checked tier by tier against Craft of Exile (every pool that can be compared matches); see `scripts/compare_craftofexile.py`.
- **ROI:** each plan gets a *Check prices on the trade site* button (a pre-filled search you open yourself; the app never searches or reads the trade site). Enter the sale price to see profit and ROI per route, and save it to the **ROI board**, which lists your crafts by expected profit.
- **Simulator:** repeat a currency until a target is hit. Reports a Monte Carlo estimate with a 95% interval, attempt percentiles, expected cost when prices are known, and the assumptions used.
- **All Crafts:** one searchable, priced list of every bench option, essence, fossil and currency in the game files, all 73 Harvest crafts and all 78 beast recipes, and the rules for how mechanics affect each other.
- **Crafting handbook:** what the special orbs, beasts, fractured bases, Eldritch implicits and the Genesis Tree are good for, checked for 3.30.
- **Automatic updates:** new game data and prices are fetched when the app starts and every 6 hours.
- **Coverage dashboard:** every known mechanic and how well it is supported. It does not claim 100%.
- **Patch gate:** if game data moves to a patch the rules weren't reviewed for, every result is flagged.
- **Market:** poe.ninja prices (cached and polite) plus manual price overrides.

Start here:
1. [docs/INSTALLATION.md](docs/INSTALLATION.md): Windows setup in 5 commands.
2. [docs/RESEARCH_REPORT.md](docs/RESEARCH_REPORT.md): Phase 0 research, feasibility, tools and sources.
3. [docs/ROADMAP.md](docs/ROADMAP.md): milestones, backlog and acceptance criteria.
4. [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md): what it can't do yet.

Other docs:
- [ARCHITECTURE](docs/ARCHITECTURE.md)
- [DATABASE_SCHEMA](docs/DATABASE_SCHEMA.md)
- [DATA_SOURCES](docs/DATA_SOURCES.md)
- [API_INTEGRATIONS](docs/API_INTEGRATIONS.md)
- [CRAFTING_RULES](docs/CRAFTING_RULES.md)
- [CRAFTING_COVERAGE](docs/CRAFTING_COVERAGE.md)
- [RESOURCES](docs/RESOURCES.md): where crafting knowledge comes from, how reliable each source is, open questions
- [MECHANICS_3_30](docs/MECHANICS_3_30.md): what exists in 3.30 and the build order for missing mechanics
- [PROBABILITY_MODELS](docs/PROBABILITY_MODELS.md)
- [COMMUNITY_RESEARCH](docs/COMMUNITY_RESEARCH.md)
- [MARKET_ANALYSIS](docs/MARKET_ANALYSIS.md)
- [SECURITY](docs/SECURITY.md)
- [TESTING](docs/TESTING.md)
- [UPDATE_GUIDE](docs/UPDATE_GUIDE.md)
- [CHANGELOG](docs/CHANGELOG.md)
- [TODO](docs/TODO.md)

Quick start (once installed):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1     # opens the app window
```

Not affiliated with Grinding Gear Games. Game data © Grinding Gear Games; for personal, non-commercial use.
