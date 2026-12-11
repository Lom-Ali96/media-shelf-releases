-- Which league and game data a recipe was saved with, so a later patch can mark it for review.
ALTER TABLE saved_recipes ADD COLUMN league TEXT NOT NULL DEFAULT '';
ALTER TABLE saved_recipes ADD COLUMN game_version TEXT NOT NULL DEFAULT '';  -- '' = saved before this was recorded
