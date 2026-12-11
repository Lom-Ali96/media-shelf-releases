-- My Notes: the user's own build and farming notes with screenshots, item texts and atlas trees.
CREATE TABLE IF NOT EXISTS journal (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,             -- build / farming / crafting / other
    title       TEXT NOT NULL,
    body        TEXT NOT NULL DEFAULT '',
    league      TEXT NOT NULL DEFAULT '',
    items       TEXT NOT NULL DEFAULT '[]', -- JSON list of item texts (game Ctrl+C or Path of Building)
    pictures    TEXT NOT NULL DEFAULT '[]', -- JSON list of screenshot names in data/recipe_pictures
    atlas_nodes TEXT NOT NULL DEFAULT '[]', -- JSON list of atlas passive ids
    links       TEXT NOT NULL DEFAULT '[]', -- JSON list of web addresses
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
