"""Replayable, bounded single-process event log with expiry."""
import threading
import time
from backend.config import settings


class ProgressStore:
    _tasks = {}
    _lock = threading.Lock()

    @classmethod
    def create(cls, task_id, journal=None):
        with cls._lock:
            cls._tasks[task_id] = {"events": [], "done": False, "updated": time.monotonic(), "journal": journal}

    @classmethod
    def prune_expired(cls, limit=100, now=None):
        now = time.monotonic() if now is None else now
        limit = max(1, int(limit))
        with cls._lock:
            expired = sorted(
                ((task["updated"], key) for key, task in cls._tasks.items()
                 if task["done"] and now - task["updated"] >= settings.TASK_TTL_SECONDS),
                key=lambda item: item[0],
            )[:limit]
            for _, key in expired:
                cls._tasks.pop(key, None)
            return len(expired)

    @classmethod
    def push(cls, task_id, event):
        with cls._lock:
            task = cls._tasks.get(task_id)
            if task:
                if task.get("journal"):
                    task["journal"].push(task_id, event)
                else:
                    task["events"].append(event)
                    task["events"] = task["events"][-100:]
                task["updated"] = time.monotonic()

    @classmethod
    def push_done(cls, task_id):
        with cls._lock:
            if task_id in cls._tasks:
                journal = cls._tasks[task_id].get("journal")
                if journal:
                    journal.finish(task_id)
                cls._tasks[task_id]["done"] = True
                cls._tasks[task_id]["updated"] = time.monotonic()

    @classmethod
    def read(cls, task_id, cursor=0):
        with cls._lock:
            task = cls._tasks.get(task_id)
            if task and task.get("journal"):
                result = task["journal"].progress(task_id, cursor)
                if result is None and task["done"]:
                    cls._tasks.pop(task_id, None)
                return result
            if task and task["done"] and time.monotonic() - task["updated"] >= settings.TASK_TTL_SECONDS:
                cls._tasks.pop(task_id)
                task = None
            if not task:
                from backend.runtime.task_store import TaskStore
                return TaskStore.for_sessions().progress(task_id, cursor)
            return list(task["events"][cursor:]), len(task["events"]), task["done"]
