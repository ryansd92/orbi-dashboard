CREATE TABLE IF NOT EXISTS observations (
  id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL,
  firmware TEXT, data TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS observations_kind_time ON observations(kind, at DESC);
CREATE TABLE IF NOT EXISTS collection_runs (
  id INTEGER PRIMARY KEY, started_at REAL NOT NULL, finished_at REAL, group_name TEXT NOT NULL,
  status TEXT NOT NULL, error TEXT, observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL,
  duration_ms REAL
);
CREATE TABLE IF NOT EXISTS devices (
  mac TEXT PRIMARY KEY, name TEXT, ip TEXT, connection TEXT, link_rate_mbps REAL,
  first_seen REAL NOT NULL, last_seen REAL NOT NULL, present INTEGER NOT NULL,
  locally_administered_mac INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, observation_id INTEGER NOT NULL REFERENCES observations(id) ON DELETE CASCADE,
  observed_at REAL NOT NULL, event_at TEXT, time_quality TEXT NOT NULL, kind TEXT NOT NULL,
  message TEXT NOT NULL, snapshot_position INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS events_time ON events(observed_at DESC);
CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
  detail TEXT NOT NULL, observation_id INTEGER NOT NULL REFERENCES observations(id) ON DELETE CASCADE,
  previous_observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS capabilities (
  name TEXT PRIMARY KEY, state TEXT NOT NULL, detail TEXT NOT NULL, checked_at REAL,
  observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL,
  verified_firmware TEXT
);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
