"""Internal SQLite journal: input, typed checkpoints and replayable SSE events.

This store is deliberately separate from the nine documented business tables.
Credentials are encrypted locally and removed as soon as the task terminates.
"""
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet

from backend.config import settings

_key_lock = threading.Lock()


class TaskStore:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.directory / "tasks.db"
        with self._connection(write=True) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, credential BLOB,
                state TEXT, events TEXT NOT NULL DEFAULT '[]',
                done INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL)""")
        self.path.chmod(0o600)

    @classmethod
    def for_sessions(cls, sessions=None):
        if sessions is None:
            from backend.database.db import SessionLocal
            sessions = SessionLocal
        with sessions() as db:
            url = db.get_bind().url
            if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:"):
                path = Path(url.database).resolve()
                return cls(path.parent / f"{path.stem}.workflow")
        return cls(settings.STORAGE_DIR / "workflow")

    @contextmanager
    def _connection(self, write=False):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:
                conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _cipher(self):
        path = self.directory / "credentials.key"
        # Only the single application process creates this key. Never replace it on restart.
        with _key_lock:
            if not path.exists():
                descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as file:
                    file.write(Fernet.generate_key())
            return Fernet(path.read_bytes())

    def create(self, task_id, payload, api_key):
        credential = self._cipher().encrypt(api_key.encode()) if api_key else None
        with self._connection(write=True) as conn:
            conn.execute("INSERT INTO tasks(id,payload,credential,updated) VALUES(?,?,?,?)",
                         (task_id, json.dumps(payload, ensure_ascii=False), credential, time.time()))

    def get(self, task_id):
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            return None
        data = dict(row)
        for key in ("payload", "state", "events"):
            data[key] = json.loads(data[key]) if data[key] is not None else None
        return data

    def credential(self, task_id):
        row = self.get(task_id)
        encrypted = row["credential"] if row else None
        return self._cipher().decrypt(encrypted).decode() if encrypted else ""

    def update_payload(self, task_id, payload):
        with self._connection(write=True) as conn:
            conn.execute("UPDATE tasks SET payload=?,updated=? WHERE id=?",
                         (json.dumps(payload, ensure_ascii=False), time.time(), task_id))

    @staticmethod
    def _append(events, event):
        kind = event["type"]
        # Stable event IDs: recovery must not append the same stage or terminal result twice.
        if any(item["type"] == kind and (kind != "step" or item["index"] == event["index"])
               for item in events):
            return
        events.append(event)

    def checkpoint(self, task_id, state, labels):
        with self._connection(write=True) as conn:
            row = conn.execute("SELECT events FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None:
                raise ValueError("Task journal missing")
            events = json.loads(row["events"])
            self._append(events, {"type": "init", "steps": labels})
            for index in range(len(state["completed"])):
                self._append(events, {"type": "step", "index": index, "total": len(labels), "label": labels[index]})
            # The step result and its completion event commit together.
            conn.execute("UPDATE tasks SET state=?,events=?,updated=? WHERE id=?", (
                json.dumps(state, ensure_ascii=False), json.dumps(events, ensure_ascii=False), time.time(), task_id))

    def push(self, task_id, event):
        with self._connection(write=True) as conn:
            row = conn.execute("SELECT events FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row:
                events = json.loads(row["events"])
                self._append(events, event)
                conn.execute("UPDATE tasks SET events=?,updated=? WHERE id=?",
                             (json.dumps(events, ensure_ascii=False), time.time(), task_id))

    def finish(self, task_id):
        with self._connection(write=True) as conn:
            conn.execute("UPDATE tasks SET done=1,credential=NULL,updated=? WHERE id=?", (time.time(), task_id))

    def progress(self, task_id, cursor=0):
        row = self.get(task_id)
        if row is None or (row["done"] and time.time() - row["updated"] >= settings.TASK_TTL_SECONDS):
            return None
        return row["events"][cursor:], len(row["events"]), bool(row["done"])

    def delete(self, task_id):
        with self._connection(write=True) as conn:
            conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def prune(self):
        with self._connection(write=True) as conn:
            conn.execute("DELETE FROM tasks WHERE done=1 AND updated<?", (time.time() - settings.TASK_TTL_SECONDS,))

    def unfinished_ids(self):
        with self._connection() as conn:
            return [row[0] for row in conn.execute("SELECT id FROM tasks WHERE done=0 ORDER BY updated")]
