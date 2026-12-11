# Update guide: new patch or league

1. The app installs new game data and prices by itself (at start and every 6 hours). *Settings → Update game data and prices now* does it at once; the Overview tab shows the result.
2. Old snapshots are kept. Data the app cannot read is put aside (`manifest.unusable.json`) and the previous snapshot stays in use.
3. Run the tests. A failing `realdata` test means the patch changed something the engine relied on. Investigate before using recommendations.
4. **If major.minor changed** (for example 3.30 → 3.31), the app marks rules as unverified. Then:
   - read the patch notes' crafting sections;
   - update `mechanics_registry.json` (statuses, notes, new mechanics, removals);
   - update `assumptions.json` if anything changed;
   - re-read the Harvest and beast pages linked in `craft_catalogue.json`, update it and `harvest_crafts.json`, then set its `reviewed_for_patch`;
   - add the new patch to `patch_changes.json` (removed or changed things that old strategies and videos may rely on, with keywords), so saved strategies get the right status;
   - set `verified_for_patch` to the new patch and `last_reviewed` to today;
   - add an entry to `CHANGELOG.md`.
5. **Hotfixes** (same major.minor): the data installs itself; run the tests. Read the hotfix notes for crafting changes.
