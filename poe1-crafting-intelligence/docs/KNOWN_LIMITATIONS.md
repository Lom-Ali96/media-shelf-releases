# Known limitations (milestone 1)

- Only the mod pools are verified (against Craft of Exile, 2026-11-26). Currency behaviour (e.g. how many mods a Chaos Orb rolls), essences, fossils and influence pools are not yet cross-checked (see TESTING.md).
- Recipe suggestions from free text are keyword-based: they find the methods and their order, not conditions like "annul if bad" or which mods a repeat should stop on; always check the steps. Reading Reddit automatically is not built (Reddit's API terms need a registered app): paste the post text.
- Collected ideas use the item's own tiers; accepting lower tiers makes the crafted item weaker than the priced one, so profit is optimistic.
- Craft Ideas is a starter list, not a profit claim; its quick plans use 0.6 s per route (rougher numbers).
- `magic_mod_count` (Transmutation/Alteration 1 vs 2 mods) and `rare_jewel_mod_count` are placeholder 50/50 assumptions.
- Fossils are experimental: forced or added mods, special fossils, sockets and quality are not modelled.
- Not simulated: veiled mods, recombinators, corruption outcomes, catalysts, enchantments, sockets, imprints, influence beasts, Awakener's Orb, Orb of Dominance, Eldritch Chaos Orb, Orb of Conflict. The All Crafts tab marks each craft with yes or no.
- Rune enchants (Runesmithing) are missing: the game-data export does not name them and no readable list was found (2026-12-07). Whether runes can still be obtained in 3.30 is unconfirmed.
- The Harvest (73) and beast (78) lists are kept by hand from poedb, which does not state the patch. They do not update themselves; the app warns when the patch changes.
- Player recipes are tried on your own item only if their steps carry over: not with a fractured start item, and not if a step waits for a mod you did not ask for.
- Eldritch and influence crafting is experimental and not yet part of planner routes (use the Simulator or a Recipe). Embers/Ichors are assumed to roll exactly their own tier; equal Exarch/Eater tiers are refused because the rule is undocumented. Eldritch Chaos, Orb of Conflict, Awakener's Orb and Orb of Dominance are not modelled; the Item Analyzer lists them.
- Partial locks are modelled, but whether a fractured mod counts among the mods they pick from is not documented (it does here). Wild Bristle Matron's odds are assumed equal. Harvest tag reforges and add/remove plus the Lynx/Wolf beastcrafts are modelled as experimental; other beastcrafts, recombinators and veiled mods are not modelled (see MECHANICS_3_30.md). Planning a craft now compares up to ~12 routes and takes about 15–20 s.
- The poe.ninja adapter was verified live on 2026-11-26, but poe.ninja has no SLA and changes its API without notice. There is no automatic league discovery yet; you type poe.ninja's short league name (e.g. `Covens`). Exchange-traded items (currency, essences, fossils, …) have no listing count, only trade volume.
- Prices are listing prices. There is no rare-item valuation, pathfinding, profit scanner or capital advisor yet.
- Route Planner: compares fixed methods (Chaos, Essence, Fossil and Harvest spam, Alteration → Regal → Exalt, staged "one side first, lock, reroll the other side" routes, fracturing, Eldritch implicits, one final bench craft) and up to 4 similar player recipes. Beast swaps, Eldritch Exalted/Annulment and multimod only appear if a player recipe uses them, and veiled orbs, imprints, recombinators and the other methods listed on the page are not modelled, so a cheaper route may exist. All routes share about 14 seconds of simulation; staged routes are estimated stage by stage, and a route needs about 30 simulated successes (or the same certainty from both stages) to count as realistic. Base item price is only included when you enter it as a manual price (poe.ninja base prices depend on item level and influence). Each route gets about 2 seconds of simulation; rare targets therefore show a minimum cost, not an estimate. The 95% cost range is shown only for routes where every try costs the same. The Alteration route depends on the placeholder `magic_mod_count`.
- Path of Building import reads rolled values, not tiers: values that fit two tiers are reported as ambiguous. Items made inside PoB have no item level; 86 is assumed and marked. Unique items and variant lines are not analysed. Jewels socketed in the passive tree are not imported. A mod that could be two different mod types is left out and listed, not guessed.
- poe.ninja and other links cannot be imported directly: copy the code shown on the page instead (poe.ninja's character data comes from an internal, protected endpoint, and the app does not use it).
- Build stages are read only from clear words in item set titles ("leveling", "campaign", "early", "endgame", "BiS" …); a level number alone does not set a stage. Saved craft projects keep the reviewed items, not the plans: plans are made again when the project is opened. Plan step texts are English in the German view, like in the Route Planner.
- Fossil routes are experimental (weights not yet checked against Craft of Exile); special fossils (Glyphic, Tangled, Hollow, Faceted, Sanctified, Gilded, Bloodstained, Fractured) are not used.
- The Elemental DPS minimum in trade links counts all elements, so an item with weak wanted mods but another strong element can still show up.
- Planning is CPU-heavy (pure Python, about 2 s per route); several plans at once slow each other down.
- ROI uses the sale price you enter and the *expected* cost of the cheapest route when you saved; it does not refresh automatically and ignores bad-luck risk. Trade links set no minimum for two-value mods ("Adds # to #"). There is no automatic rare-item valuation (the app must not read the trade site).
- Basic-format (Ctrl+C) parsing can be ambiguous; the app says so. Use Ctrl+Alt+C.
- Mod values are stored as the raw game-file integers: for example, life regeneration per minute in the files versus per second on the item text.
- Simulation speed is about 0.27 ms per Chaos Orb on a bow (0.5 ms on a ring) in pure Python, after the mod-pool cache. A request is capped at 5 million attempts × runs.
- Special bases: a magic item's limit is assumed to be the smaller of 1 and the rare limit, and the larger values some of these bases give are not applied to the numbers shown. The breach ring rule is read literally from its implicit.
- Spreadsheet crafts were checked against the game files, patch notes and price list. Nobody repeated them in the game.
- Shopping searches of the spreadsheet crafts were saved in older leagues; the app only swaps the league name in the link. The finished-item modifiers were read from pictures by eye, so a number can be misread; the original picture is one click away. The saved spreadsheet is shown as its author wrote it, including parts that are outdated in 3.30, and a newer version does not change the app's own summaries. Its colours and borders are not shown. Handbook tips on when to use something are the author's experience.
- Strategies: no ready-made atlas trees are included, because no source could be checked. The starter texts come from articles and patch notes and were not played. Choices inside an atlas passive are not part of the official link or a saved tree. Profit is what you type in.
- The act route was made for 3.29; its steps were not all rechecked for 3.30. Your ticks are stored in the browser, not in the database.
- The UI is a single HTML page; there are no charts yet.
- Overlay: Windows only, English item text, and the game must run in Windowed or Windowed Fullscreen (nothing can be drawn over exclusive fullscreen). It cannot see which one-off steps you already did, so it says "if not done yet".
- Most Maxroll recipes in the library are from March 2024 (3.24) and marked *older patch*. Tiers were matched to today's data by value, so the odds quoted in the notes can differ from the simulation. Steps after an unmodelled craft (veiled, imprint) are only described.
- Reddit could not be read automatically, so the library contains no Reddit threads yet. Paste a post into *Recipes* to add one.

## Screen and screenshot reading
- Text recognition is Windows' own (only the languages installed in Windows; English game text was read correctly with the German engine in tests). It was tested on item pictures from the og itemcraft spreadsheet, **not yet on the live game**: tooltip size, screen scaling and game font may change how well it reads.
- The live overlay looks at a 1500 × 1400 pixel area around the mouse. Items shown far from the mouse are not seen.
- Items saved from the screen are less exact than Ctrl+Alt+C: tiers are unknown, a magic item whose name hides the base is not recognised, and the rarity is guessed from the name lines. Check the text in Item Analyzer.
- Only the newest saved item is kept, and it is analysed only while the app window is open (the overlay says so after 8 seconds).
- Item Bases: requirements are those of the plain base; modifiers can raise the level needed.
- The Simulator's example run is one random run (at most 8 tries shown); the chances come from all runs.
- Craft tab chances: only for methods usable right away (not for essences, fossils or other methods with options), and "≈" values come from 200 tries, so they can be a few percent off.
- A line that only looks like a mod is shown as uncertain; its tier is not known. Values above the normal range (e.g. influence or elevated mods) are shown as uncertain too.
- The German translation covers the web app. The small overlay window stays English.


## Patch notes and farming profits
- The app finds new official patch notes and links them, but it does not change its crafting rules from their text by itself: game data (mods, weights, bases) and prices update automatically, rule changes need a check. If GGG changes the forum page layout, the check reports a problem until `knowledge/patchnotes.py` is adjusted.
- Farming profits are dated reports from players or your own estimates. They are not checked and age quickly.
- The farming guides used give no atlas tree links; build the tree in the Strategies tab and save it.
