-- Your real crafts next to the app's estimate, so the estimates can learn from them (engine/learning.py).
CREATE TABLE IF NOT EXISTS craft_results (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    label           TEXT NOT NULL,             -- route or recipe name
    method          TEXT NOT NULL,             -- the currency most of the estimated cost was in
    base            TEXT NOT NULL DEFAULT '',
    recipe_id       INTEGER,                   -- set when logged from a saved recipe
    predicted_chaos REAL,                      -- the app's estimate when you logged it (NULL: no prices)
    actual_chaos    REAL NOT NULL,             -- what it really cost you
    actual_tries    INTEGER,
    finished        INTEGER NOT NULL,          -- 0: gave up (the cost so far still counts)
    note            TEXT NOT NULL DEFAULT '',
    league          TEXT NOT NULL DEFAULT '',
    game_version    TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
