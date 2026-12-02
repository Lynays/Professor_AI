-- Stable terminal timestamp for bounded journal retention. Legacy terminal rows
-- use their existing updated value as the best available completion timestamp.
ALTER TABLE tasks ADD COLUMN finished_at REAL;
UPDATE tasks SET finished_at=updated WHERE done=1 AND finished_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_expiry ON tasks(done, finished_at);
