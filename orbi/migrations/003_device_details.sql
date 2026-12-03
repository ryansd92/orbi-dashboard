CREATE TABLE device_details (
    mac TEXT PRIMARY KEY REFERENCES devices(mac) ON DELETE CASCADE,
    model TEXT, type TEXT, brand TEXT,
    name_user_set INTEGER, model_user_set INTEGER, type_user_set INTEGER,
    observed_at REAL NOT NULL,
    observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL
);
