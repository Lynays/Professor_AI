ALTER TABLE lectures ADD COLUMN archived_at DATETIME;
ALTER TABLE lectures ADD COLUMN deleted_at DATETIME;
ALTER TABLE lectures ADD COLUMN lifecycle_revision INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_lectures_library ON lectures(deleted_at, archived_at, created_at, id);
