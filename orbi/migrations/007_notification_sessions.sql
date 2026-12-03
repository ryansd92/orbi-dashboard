-- Separate table keeps older running collectors' two-column presence writes valid.
CREATE TABLE notification_sessions (
    mac TEXT PRIMARY KEY REFERENCES notification_devices(mac) ON DELETE CASCADE,
    started_at REAL NOT NULL,
    start_after REAL,
    start_observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL,
    last_present_at REAL NOT NULL,
    last_present_observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL,
    first_absent_at REAL,
    first_absent_observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL,
    departure_alerted INTEGER NOT NULL DEFAULT 0,
    device TEXT NOT NULL
);
ALTER TABLE notification_outbox ADD COLUMN details TEXT;
