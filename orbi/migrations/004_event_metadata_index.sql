-- Searchable metadata only. Event messages remain encrypted in live databases.
CREATE INDEX IF NOT EXISTS events_category_time ON events(kind, observed_at DESC, id DESC);
