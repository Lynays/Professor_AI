"""Internal SQLite journal: input, typed checkpoints and replayable SSE events.

This store is deliberately separate from the nine documented business tables.
Credentials are encrypted locally and removed as soon as the task terminates.
"""
import json
import hashlib
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet

from backend.config import settings
from backend.skills.registry import CURRENT_VERSION

_key_lock = threading.Lock()
_MIGRATIONS_DIR = Path(__file__).with_name("migrations")


class RuntimeInputs(dict):
    """Carry the job's prompt selection to restore without adding a checkpoint field."""

    def __init__(self, state, prompt_version):
        super().__init__(state)
        self.prompt_version = prompt_version


def _apply_migrations(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, applied_at REAL NOT NULL)""")
    applied = {row["version"]: row["checksum"]
               for row in conn.execute("SELECT version,checksum FROM schema_migrations")}
    paths = sorted(_MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
    expected_versions = list(range(1, len(paths) + 1))
    versions = [int(path.name.split("_", 1)[0]) for path in paths]
    if versions != expected_versions:
        raise RuntimeError("Task journal migration versions must be contiguous")
    if set(applied) - set(versions):
        raise RuntimeError("Task journal has an unknown applied migration")
    for path, version in zip(paths, versions):
        script = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(script.encode("utf-8")).hexdigest()
        if version in applied:
            if applied[version] != checksum:
                raise RuntimeError(f"Task journal migration checksum mismatch: {version}")
            continue
        if any(previous not in applied for previous in range(1, version)):
            raise RuntimeError(f"Task journal migration prerequisite missing: {version}")
        statement = ""
        for line in script.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                if statement.strip():
                    conn.execute(statement)
                statement = ""
        if statement.strip():
            raise RuntimeError(f"Incomplete task journal migration: {version}")
        conn.execute("INSERT INTO schema_migrations(version,checksum,applied_at) VALUES(?,?,?)",
                     (version, checksum, time.time()))
        applied[version] = checksum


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
            _apply_migrations(conn)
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
        if "teaching_spec" in payload:
            payload = {"prompt_version": CURRENT_VERSION, **payload}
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
        payload, state = data["payload"], data["state"]
        queued_legacy = (state is None and "model" in payload and "prompt" in payload
                         and payload.get("prompt_version") != CURRENT_VERSION)
        if isinstance(state, dict) or queued_legacy:
            # Even before the first checkpoint an admitted job may predate this release.
            # An empty mapping still tells LectureFlow to start from the supplied inputs.
            version = payload.get("prompt_version", (state or {}).get("prompt_version", "v1"))
            data["state"] = RuntimeInputs(state or {}, version)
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
            finished = time.time()
            conn.execute("UPDATE tasks SET done=1,credential=NULL,updated=?,finished_at=COALESCE(finished_at,?) WHERE id=?",
                         (finished, finished, task_id))

    def progress(self, task_id, cursor=0):
        row = self.get(task_id)
        finished_at = (row["finished_at"] or row["updated"]) if row and row["done"] else None
        if row is None or (finished_at is not None and time.time() - finished_at >= settings.TASK_TTL_SECONDS):
            return None
        return row["events"][cursor:], len(row["events"]), bool(row["done"])

    def delete(self, task_id):
        with self._connection(write=True) as conn:
            conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def prune(self, limit=100, now=None):
        cutoff = (time.time() if now is None else now) - settings.TASK_TTL_SECONDS
        limit = max(1, int(limit))
        with self._connection(write=True) as conn:
            cursor = conn.execute("""DELETE FROM tasks WHERE id IN (
                SELECT id FROM tasks WHERE done=1 AND COALESCE(finished_at,updated)<?
                ORDER BY COALESCE(finished_at,updated),id LIMIT ?)""", (cutoff, limit))
            return cursor.rowcount

    def unfinished_ids(self):
        with self._connection() as conn:
            return [row[0] for row in conn.execute("SELECT id FROM tasks WHERE done=0 ORDER BY updated")]
