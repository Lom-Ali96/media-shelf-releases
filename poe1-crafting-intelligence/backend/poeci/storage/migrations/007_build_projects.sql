-- Craft projects made from a Path of Building build: the original code and the reviewed items.
CREATE TABLE IF NOT EXISTS build_projects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    code       TEXT NOT NULL,   -- the build exactly as pasted
    items      TEXT NOT NULL,   -- JSON list: items after review (stage, item level, wanted mods)
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
