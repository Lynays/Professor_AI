"""Course library queries and compare-and-swap lifecycle changes."""
import base64
from datetime import datetime, UTC
import hashlib
import hmac
import json
import secrets

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, text
from backend.database.models import Lecture, GenerationTask, Practice
from backend.services.lecture_access import lecture_write_transaction

_CURSOR_KEY = secrets.token_bytes(32)
_EPOCH = datetime(1970, 1, 1)


def _time(value):
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)).isoformat().replace('+00:00', 'Z') if value else None


def _state(lecture):
    return 'trashed' if lecture.deleted_at else 'archived' if lecture.archived_at else 'active'


def _error(code, message, status=409):
    return HTTPException(status, {'code':code, 'message':message})


def _busy_ids(db, ids):
    generating = {row[0] for row in db.query(GenerationTask.lecture_id).filter(
        GenerationTask.lecture_id.in_(ids), GenerationTask.status.in_(['queued','running']))}
    grading = {row[0] for row in db.query(Practice.lecture_id).filter(
        Practice.lecture_id.in_(ids), Practice.status == 'grading')}
    return generating, grading


def _item(lecture, generating, grading):
    state = _state(lecture)
    # Note: MCP draft courses (status == "draft") intentionally remain trashable/archivable so users
    # can clean up abandoned drafts; MCP write paths guard against deleted_at inside transactions.
    reason = ('课程正在生成，完成后再操作' if lecture.status == 'generating' or lecture.id in generating
              else '练习正在批改，完成后再操作' if lecture.id in grading else None)
    actions = {'active':['archive','trash'], 'archived':['unarchive','trash'], 'trashed':['restore']}[state]
    return {'id':lecture.id, 'title':lecture.title or '未命名课程', 'status':lecture.status or 'completed',
            'lifecycle':state, 'created_at':_time(lecture.created_at or _EPOCH),
            'archived_at':_time(lecture.archived_at), 'deleted_at':_time(lecture.deleted_at),
            'lifecycle_revision':lecture.lifecycle_revision, 'allowed_actions':[] if reason else actions,
            'blocked_reason':reason, 'source_type': getattr(lecture, 'source_type', None) or 'web',
            'source_agent': getattr(lecture, 'source_agent', None)}


def _cursor(view, timestamp, lecture_id):
    body = json.dumps({'v':1,'view':view,'at':_time(timestamp or _EPOCH),'id':lecture_id},
                      sort_keys=True,separators=(',',':')).encode()
    encoded = base64.urlsafe_b64encode(body).decode().rstrip('=')
    return encoded+'.'+hmac.new(_CURSOR_KEY,body,hashlib.sha256).hexdigest()


def _boundary(cursor, view):
    try:
        encoded, signature = cursor.split('.')
        body = base64.b64decode(encoded+'='*(-len(encoded)%4), altchars=b'-_', validate=True)
        if not hmac.compare_digest(signature, hmac.new(_CURSOR_KEY,body,hashlib.sha256).hexdigest()):
            raise ValueError()
        data = json.loads(body)
        if set(data) != {'v','view','at','id'} or data['v'] != 1 or data['view'] != view:
            raise ValueError()
        if type(data['id']) is not int or data['id'] <= 0 or not data['at'].endswith('Z'):
            raise ValueError()
        timestamp = datetime.fromisoformat(data['at'].replace('Z','+00:00')).astimezone(UTC).replace(tzinfo=None)
        return timestamp, data['id']
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        raise _error('LECTURE_CURSOR_INVALID', '列表游标无效，请重新加载该分类', 422)


class LectureLifecycleService:
    @staticmethod
    def list(db, view='active', limit=30, cursor=None):
        boundary = _boundary(cursor, view) if cursor else None
        db.rollback()
        db.execute(text('BEGIN'))  # Explicit SQLite read snapshot for rows and counts.
        try:
            active = and_(Lecture.deleted_at.is_(None), Lecture.archived_at.is_(None))
            archived = and_(Lecture.deleted_at.is_(None), Lecture.archived_at.isnot(None))
            trash = Lecture.deleted_at.isnot(None)
            counts = db.query(func.sum(case((active,1),else_=0)),
                              func.sum(case((archived,1),else_=0)),
                              func.sum(case((trash,1),else_=0))).one()
            key = {'active':func.coalesce(Lecture.created_at,_EPOCH),
                   'archived':Lecture.archived_at,'trash':Lecture.deleted_at}[view]
            query = db.query(Lecture).filter({'active':active,'archived':archived,'trash':trash}[view])
            if boundary:
                timestamp, lecture_id = boundary
                query = query.filter(or_(key < timestamp, and_(key == timestamp, Lecture.id < lecture_id)))
            rows = query.order_by(key.desc(),Lecture.id.desc()).limit(limit+1).all()
            page = rows[:limit]
            generating, grading = _busy_ids(db, [lecture.id for lecture in page])
            last = page[-1] if page else None
            timestamp = getattr(last, {'active':'created_at','archived':'archived_at','trash':'deleted_at'}[view]) if last else None
            return {'items':[_item(row,generating,grading) for row in page],
                    'next_cursor':_cursor(view,timestamp,last.id) if len(rows)>limit else None,
                    'counts':dict(zip(('active','archived','trash'),[int(value or 0) for value in counts]))}
        finally:
            db.rollback()

    @staticmethod
    def change(db, lecture_id, action, expected_revision):
        with lecture_write_transaction(db):
            lecture = db.query(Lecture).populate_existing().filter_by(id=lecture_id).first()
            if not lecture:
                raise _error('LECTURE_NOT_FOUND', '课程不存在', 404)
            if lecture.lifecycle_revision != expected_revision:
                raise _error('LECTURE_REVISION_CONFLICT','该课程已在其他页面更新，请刷新后重试')
            generating, grading = _busy_ids(db,[lecture_id])
            current = _item(lecture,generating,grading)
            if current['blocked_reason']:
                raise _error('LECTURE_BUSY',current['blocked_reason'])
            state = current['lifecycle']
            if state == 'trashed' and action in ('archive','unarchive'):
                raise _error('LECTURE_ACTION_INVALID','回收站课程须先恢复后再归档')
            changes = {}
            now = datetime.now(UTC).replace(tzinfo=None)
            if action == 'archive' and state == 'active': changes['archived_at'] = now
            elif action == 'unarchive' and state == 'archived': changes['archived_at'] = None
            elif action == 'trash' and state != 'trashed': changes['deleted_at'] = now
            elif action == 'restore' and state == 'trashed': changes['deleted_at'] = None
            if changes:
                changes['lifecycle_revision'] = expected_revision+1
                affected = db.query(Lecture).filter_by(id=lecture_id,lifecycle_revision=expected_revision).update(changes,synchronize_session=False)
                if affected != 1:
                    raise _error('LECTURE_REVISION_CONFLICT','该课程已在其他页面更新，请刷新后重试')
                lecture = db.query(Lecture).populate_existing().filter_by(id=lecture_id).one()
            result = {'success':True,'lecture':_item(lecture,generating,grading)}
        return result
