-- Favourite atlas trees: shown first in the Strategies tab, one click to open and follow.
ALTER TABLE strategies ADD COLUMN favourite INTEGER NOT NULL DEFAULT 0;
