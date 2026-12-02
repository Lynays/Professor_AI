ALTER TABLE settings ADD COLUMN provider VARCHAR(20);
UPDATE settings SET provider = CASE WHEN use_local_model THEN 'ollama' ELSE 'openrouter' END WHERE provider IS NULL;
