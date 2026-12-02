CREATE TABLE IF NOT EXISTS chat_requests (
    lecture_id INTEGER NOT NULL REFERENCES lectures(id),
    request_id VARCHAR(128) NOT NULL,
    digest VARCHAR(64) NOT NULL,
    owner VARCHAR(32),
    lease_until FLOAT,
    chat_id INTEGER REFERENCES chat_history(id),
    PRIMARY KEY (lecture_id, request_id)
);
