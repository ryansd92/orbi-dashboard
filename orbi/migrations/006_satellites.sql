CREATE TABLE satellites (
    mac TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    first_seen REAL NOT NULL,
    last_seen REAL NOT NULL,
    present INTEGER NOT NULL CHECK(present IN (0, 1)),
    observation_id INTEGER REFERENCES observations(id) ON DELETE SET NULL
);
UPDATE capabilities SET detail='Read-only GetAllSatellites; selected identity and backhaul fields. UI comparison is firmware-specific.'
WHERE name='satellites' AND state='untested';
