"""Shared visibility and short write transactions for course-related operations."""
from contextlib import contextmanager
from fastapi import HTTPException
from sqlalchemy import text
from backend.database.models import Lecture


def active_lectures(query):
    return query.filter(Lecture.deleted_at.is_(None), Lecture.archived_at.is_(None))


def get_accessible_lecture(db, lecture_id):
    lecture = db.query(Lecture).populate_existing().filter(
        Lecture.id == lecture_id, Lecture.deleted_at.is_(None)).first()
    if lecture is None:
        raise HTTPException(404, '课程已移入回收站或不存在')
    return lecture


@contextmanager
def lecture_write_transaction(db):
    # Callers capture model inputs first, release the read snapshot, then reacquire
    # visibility under the same SQLite writer lock used by lifecycle mutations.
    if db.new or db.dirty or db.deleted:
        raise RuntimeError('A lecture write transaction must begin without pending changes')
    db.rollback()
    db.execute(text('BEGIN IMMEDIATE'))
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise
