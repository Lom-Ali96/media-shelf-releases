-- Your own farming, boss and levelling plans with an optional atlas tree (Strategies tab).
CREATE TABLE IF NOT EXISTS strategies (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    category     TEXT NOT NULL,       -- atlas, farming, bosses or levelling
    name         TEXT NOT NULL,
    patch        TEXT NOT NULL,       -- e.g. 3.30
    setup        TEXT NOT NULL,       -- maps, Threads, fragments
    notes        TEXT NOT NULL,
    source_url   TEXT NOT NULL,
    nodes        TEXT NOT NULL,       -- JSON list of atlas passive ids
    cost_chaos   REAL,                -- per map or run
    return_chaos REAL,
    minutes      REAL,
    updated_at   TEXT NOT NULL
);
