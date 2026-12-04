-- Offline classroom evaluations synced back to the original signed kit.
-- The ledger keeps one row per client-generated record reference so retries
-- are idempotent; revision is the client-side monotonic correction marker.
CREATE TABLE IF NOT EXISTS lesson_feedback (
    ref TEXT PRIMARY KEY,
    kit TEXT NOT NULL REFERENCES lesson_kits(code),
    entry INTEGER NOT NULL REFERENCES notebook_entries(id),
    audience TEXT NOT NULL,
    reaction TEXT NOT NULL CHECK(reaction IN ('clear','confusing','skipped')),
    note TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision>=1),
    status TEXT NOT NULL CHECK(status IN ('applied','stale')),
    batch TEXT,
    received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(kit,entry) REFERENCES kit_entries(kit,entry)
);
CREATE INDEX IF NOT EXISTS lesson_feedback_kit_entry ON lesson_feedback(kit,entry,revision);
CREATE INDEX IF NOT EXISTS lesson_feedback_audience ON lesson_feedback(audience,entry);
-- Current observation gains a correction watermark; existing online rows start at revision 1.
ALTER TABLE teaching_observations ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
