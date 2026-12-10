-- Craft guide: ticked steps, own notes and attached sources (links, screenshots) per saved recipe.
ALTER TABLE saved_recipes ADD COLUMN progress TEXT NOT NULL DEFAULT '[]';  -- JSON list of ticked step numbers (from 1)
ALTER TABLE saved_recipes ADD COLUMN notes TEXT NOT NULL DEFAULT '';
ALTER TABLE saved_recipes ADD COLUMN sources TEXT NOT NULL DEFAULT '[]';   -- JSON list of {kind: link|picture, ref, note}
