CREATE TABLE firmware_catalog (
    model TEXT PRIMARY KEY,
    data TEXT,
    checked_at REAL,
    attempted_at REAL NOT NULL,
    next_attempt_at REAL NOT NULL,
    failures INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL
);
