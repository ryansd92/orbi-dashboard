CREATE TABLE notification_devices (
  mac TEXT PRIMARY KEY, absent_samples INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE notification_outbox (
  id INTEGER PRIMARY KEY, observation_id INTEGER NOT NULL REFERENCES observations(id) ON DELETE CASCADE,
  previous_observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL,
  mac TEXT NOT NULL, kind TEXT NOT NULL, created_at REAL NOT NULL,
  destination TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
  next_attempt_at REAL NOT NULL DEFAULT 0, sent_at REAL, error TEXT,
  UNIQUE(observation_id,mac,kind)
);
CREATE INDEX notification_pending ON notification_outbox(status,next_attempt_at);
