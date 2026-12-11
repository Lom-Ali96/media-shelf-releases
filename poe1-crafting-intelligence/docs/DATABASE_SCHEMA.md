# Database schema

Game data is **not** stored in SQL. Each patch is an immutable JSON snapshot under `data/snapshots/<game version>/`, with a `manifest.json` recording the source URL, SHA-256 and import time for each file. SQLite holds user and market state. Any calculation stores the `game_version` and market snapshot id it used, so it can be reproduced later.

## Implemented (migration `001_initial.sql`)

| Table | Purpose |
|---|---|
| `schema_migrations` | Applied migration files |
| `settings` | Key/value settings (league, …; `patch_notes` = last list of official patch notes, `patch_notes_seen` = newest one marked as read) |
| `version_checks` | History of game-data and league version observations |
| `market_snapshots` | One row per fetch, with the raw payload kept for provenance and backtesting |
| `prices` | Normalised rows per snapshot (`is_listing_price = 1`: asking price, not a sale) |
| `price_overrides` | Your manual prices; these take priority over fetched ones |
| `inventory` | Currency and materials per league (UI comes in Phase 10) |
| `saved_recipes` | (`003_saved_recipes.sql`) Recipes from Reddit/guides/notes: base, wanted mods, edited steps, source link and text; since `005_recipe_guide.sql` also ticked steps (`progress`), own `notes` and attached `sources` (links, screenshot names) |
| `build_projects` | (`007`) Craft projects from the Build Import: name, the original Path of Building code, the reviewed items as JSON |
| `journal` | (`008`) My Notes: kind, title, text, league, item texts, screenshot names, atlas passive ids and links (JSON lists) |
| `craft_results` | (`010`) Your real crafts: route or recipe name, method (main currency), base, the app's estimate at the time, what it really cost, tries, finished or gave up, note, league, game data. Used by `engine/learning.py` |
| `saved_recipes.league`, `.game_version` | (`009`) League and game data a recipe was saved with; used for its status (viable / needs review / outdated) |
| `saved_ideas` | (`003`) Collected craft ideas (from the Item Analyzer or PoB import), price seen, cheapest planned route and cost |
| `saved_plans` | (`002_saved_plans.sql`) Crafts saved from the Route Planner: wanted mods, your sale price, cheapest route and its expected cost when saved (ROI board) |

## Planned entity relationship diagram

```mermaid
erDiagram
    GAME_PATCH ||--o{ LEAGUE : has
    GAME_PATCH ||--o{ DATA_SNAPSHOT : "imported as"
    DATA_SNAPSHOT ||--o{ SIMULATION_JOB : "computed with"
    MARKET_SNAPSHOT ||--o{ PRICE : contains
    MARKET_SNAPSHOT ||--o{ SIMULATION_JOB : "priced with"
    COMMUNITY_SOURCE ||--o{ RECIPE : "extracted into"
    RECIPE ||--o{ RECIPE_STEP : has
    RECIPE_STEP ||--o{ RECIPE_CONDITION : "branches on"
    RECIPE ||--o{ VALIDATION_RESULT : "validated by"
    VALIDATION_RESULT }o--|| DATA_SNAPSHOT : "under patch"
    RECIPE ||--o{ OPPORTUNITY : "priced into"
    OPPORTUNITY }o--|| MARKET_SNAPSHOT : "as of"
    SIMULATION_JOB ||--|| SIMULATION_RESULT : produces
    PROJECT ||--o{ TRANSACTION : records
    PROJECT }o--o| RECIPE : follows
    TRANSACTION ||--o| SALE : "may be"
    INVENTORY_ITEM }o--|| LEAGUE : in
    ALERT }o--o| OPPORTUNITY : about
```

Planned tables by phase:
- **Phase 4:** `simulation_jobs`, `simulation_results`.
- **Phase 6:** `community_sources`, `source_evidence`, `recipes`, `recipe_steps`, `recipe_conditions`, `recipe_outcomes`, `validation_results`.
- **Phase 9:** `opportunities`, `comparable_items`, `item_valuations`, `build_demand_indicators`.
- **Phase 10:** `projects`, `transactions`, `sales`, `pnl_records`.
- **Phase 11:** `alerts`, `update_history`.

## `strategies` (migration 004)

One row per saved strategy: category, name, patch, setup, notes, source link, chosen atlas passives (JSON), cost and return per map, minutes per map. See `004_strategies.sql`. Since `006_strategy_favourite.sql` also `favourite` (0/1; favourites are listed first).

## Migrations

These are numbered SQL files in `backend/poeci/storage/migrations/`, applied automatically on start and recorded in `schema_migrations`. A file is never edited after it has shipped; changes go in a new file.

## Indexing

- `(source, league, category, fetched_at)` on snapshots.
- `name` on prices.
- `(kind, checked_at)` on version checks.

New indexes get added when a query shows up in profiling.

## Backups

The database is a single file: `data/poeci.sqlite3`. `scripts\backup.ps1` copies it with a timestamp. Snapshots can always be downloaded again but are kept for reproducibility.
