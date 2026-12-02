"""SQLite-backed ownership of one logical student question across retries/workers."""
from contextlib import contextmanager
import hashlib
import json
import logging
import os
from threading import Event, Lock, Thread
import time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout
from backend.config import settings
from backend.database.models import ChatHistory, ChatRequestRecord
from backend.services.lecture_access import get_accessible_lecture, lecture_write_transaction
from backend.services.visual_blocks import chat_detail


logger = logging.getLogger(__name__)
_HEARTBEAT_SECONDS = 15
# A local retry can see a clock jump before the next durable heartbeat.
_active_owners = set()
_owners_lock = Lock()


def processing():
    return HTTPException(409, {"code": "request_processing", "message": "原提问正在处理"},
                         headers={"Retry-After": "1"})


class ChatAttempt:
    def __init__(self, lecture_id, request_id, section_id, question, context):
        self.key = (lecture_id, request_id)
        payload = [section_id, question, context.model_dump() if context else None]
        self.digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                                 separators=(",", ":")).encode()).hexdigest()
        self.owner = uuid4().hex
        self.lease_seconds = max(60, 2 * settings.MODEL_REQUEST_TIMEOUT_SECONDS)

    def check(self, db):
        row = db.get(ChatRequestRecord, self.key, populate_existing=True)
        if row is not None:
            if row.digest != self.digest:
                raise HTTPException(409, {"code": "request_id_conflict", "message": "发送编号已用于另一条问题，请重新发送"})
            if row.chat_id is not None:
                return row, chat_detail(db.get(ChatHistory, row.chat_id))
            if row.owner:
                with _owners_lock:
                    local_owner = (os.getpid(), row.owner) in _active_owners
                if local_owner or row.lease_until > time.time():
                    raise processing()
        return row, None

    def acquire(self, db):
        with lecture_write_transaction(db):
            get_accessible_lecture(db, self.key[0])
            row, replay = self.check(db)
            if replay is not None:
                return replay
            if row is None:
                row = ChatRequestRecord(lecture_id=self.key[0], request_id=self.key[1], digest=self.digest)
                db.add(row)
            row.owner = self.owner
            row.lease_until = time.time() + self.lease_seconds

    def owner_update(self):
        return update(ChatRequestRecord).where(
            ChatRequestRecord.lecture_id == self.key[0],
            ChatRequestRecord.request_id == self.key[1],
            ChatRequestRecord.owner == self.owner,
            ChatRequestRecord.chat_id.is_(None),
        )

    @contextmanager
    def keep_alive(self, engine):
        stop = Event()
        identity = (os.getpid(), self.owner)

        def renew():
            while not stop.wait(_HEARTBEAT_SECONDS):
                try:
                    with engine.begin() as connection:
                        result = connection.execute(self.owner_update().values(
                            lease_until=time.time() + self.lease_seconds))
                        if not result.rowcount:
                            return
                except (OperationalError, PoolTimeout):
                    logger.warning("Could not renew chat request lease; will retry", exc_info=True)

        worker = Thread(target=renew, name="chat-lease-heartbeat", daemon=True)
        with _owners_lock:
            _active_owners.add(identity)
        try:
            worker.start()
            yield
        finally:
            stop.set()
            if worker.ident is not None:
                worker.join()
            with _owners_lock:
                _active_owners.discard(identity)

    def owned_record(self, db):
        # Called under the same writer lock as the history insert.
        row = db.get(ChatRequestRecord, self.key, populate_existing=True)
        if row is None or (row.chat_id is None and row.owner != self.owner):
            raise processing()
        return row

    def release(self, db):
        with lecture_write_transaction(db):
            db.execute(self.owner_update().values(owner=None, lease_until=None))
