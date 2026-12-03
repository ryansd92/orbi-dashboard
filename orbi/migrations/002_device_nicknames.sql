-- User-owned labels are separate from router-owned device observations.
CREATE TABLE IF NOT EXISTS device_nicknames (
  mac TEXT PRIMARY KEY REFERENCES devices(mac) ON DELETE CASCADE,
  nickname TEXT NOT NULL CHECK(length(nickname) BETWEEN 1 AND 80),
  updated_at REAL NOT NULL
);
