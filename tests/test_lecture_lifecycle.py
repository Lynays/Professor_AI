"""Lifecycle state, access, transactional races and additive business migrations."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import threading

import pytest
from sqlalchemy import create_engine, inspect, text

from test_phase1 import system, make_lecture, FakeCrew, practice_output
from backend.database.init_db import init_database
from backend.database.models import Lecture, ChatHistory, Practice, PracticeQuestion, StudentProfile, GenerationTask
from backend.runtime.agent_manager import AgentManager
from backend.runtime.task_store import TaskStore
from backend.core.progress_store import ProgressStore
from backend.services.profile_service import ProfileService


def change(client, lecture_id, action, revision=0):
    return client.patch(f'/api/lecture/{lecture_id}/lifecycle',
                        json={'action': action, 'expected_revision': revision})


def library(client, view='active', **params):
    return client.get('/api/lecture-library', params={'view': view, **params})


def item(client, lecture_id, view='active'):
    return next(row for row in library(client, view).json()['items'] if row['id'] == lecture_id)


@pytest.mark.parametrize('initial_archived', [False, True])
def test_archive_trash_restore_preserves_original_category_and_files(system, initial_archived):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    pdf = directory/'book.pdf'; pdf.write_bytes(b'%PDF-synthetic')
    with sessions() as db:
        lecture = db.get(Lecture, lecture_id); lecture.pdf_path = str(pdf)
        db.add(ChatHistory(lecture_id=lecture_id, question='Q', answer='A'))
        db.add(Practice(lecture_id=lecture_id)); db.commit()
    revision = 0
    if initial_archived:
        result = change(client, lecture_id, 'archive', revision)
        assert result.status_code == 200
        revision += 1
        assert client.get(f'/api/lecture/{lecture_id}').status_code == 200
        assert client.get(f'/api/lecture/{lecture_id}/pdf').content == b'%PDF-synthetic'
        assert client.get('/api/history/pdfs').json() == []
    result = change(client, lecture_id, 'trash', revision)
    assert result.status_code == 200
    deleted = result.json()['lecture']
    assert deleted['lifecycle'] == 'trashed' and deleted['deleted_at'].endswith('Z')
    assert library(client, 'trash').json()['counts'] == {'active': 0, 'archived': 0, 'trash': 1}
    assert client.get('/api/history/lectures').json() == []
    assert client.get('/api/history/pdfs').json() == []
    assert client.get(f'/api/lecture/{lecture_id}').status_code == 404
    assert client.get(f'/api/lecture/{lecture_id}/pdf').status_code == 404
    assert pdf.read_bytes() == b'%PDF-synthetic' and (directory/'lesson.md').exists()
    restored = change(client, lecture_id, 'restore', revision+1)
    assert restored.status_code == 200
    row = restored.json()['lecture']
    assert row['lifecycle'] == ('archived' if initial_archived else 'active')
    assert row['deleted_at'] is None and row['id'] == lecture_id
    assert row['status'] == 'completed' and row['lifecycle_revision'] == revision+2
    with sessions() as db:
        assert db.query(ChatHistory).count() == 1 and db.query(Practice).count() == 1
        assert db.get(Lecture, lecture_id).prompt == '学习'
    if initial_archived:
        assert change(client, lecture_id, 'unarchive', revision+2).json()['lecture']['lifecycle'] == 'active'


def test_idempotency_revision_and_invalid_transitions(system):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    assert change(client, lecture_id, 'unarchive').json()['lecture']['lifecycle_revision'] == 0
    assert change(client, lecture_id, 'restore').json()['lecture']['lifecycle_revision'] == 0
    assert change(client, lecture_id, 'archive').status_code == 200
    assert change(client, lecture_id, 'archive', 1).json()['lecture']['lifecycle_revision'] == 1
    stale = change(client, lecture_id, 'archive', 0)
    assert stale.status_code == 409 and stale.json()['detail']['code'] == 'LECTURE_REVISION_CONFLICT'
    assert change(client, lecture_id, 'trash', 1).status_code == 200
    assert change(client, lecture_id, 'trash', 2).json()['lecture']['lifecycle_revision'] == 2
    invalid = change(client, lecture_id, 'archive', 2)
    assert invalid.status_code == 409 and invalid.json()['detail']['code'] == 'LECTURE_ACTION_INVALID'
    assert change(client, lecture_id, 'unarchive', 2).status_code == 409
    assert change(client, 99999, 'trash').status_code == 404
    for body in ({'action': 'purge', 'expected_revision': 2}, {'action': 'trash'},
                 {'action': 'trash', 'expected_revision': -1},
                 {'action': 'trash', 'expected_revision': True},
                 {'action': 'trash', 'expected_revision': 2, 'deleted_at': 'fake'}):
        assert client.patch(f'/api/lecture/{lecture_id}/lifecycle', json=body).status_code == 422


@pytest.mark.parametrize('busy', ['generating', 'queued', 'running', 'grading'])
def test_busy_courses_are_independently_rejected(system, busy):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    with sessions() as db:
        if busy == 'generating': db.get(Lecture, lecture_id).status = busy
        elif busy == 'grading': db.add(Practice(lecture_id=lecture_id, status='grading'))
        else: db.add(GenerationTask(id=f'busy-{busy}', lecture_id=lecture_id, status=busy))
        db.commit()
    row = item(client, lecture_id)
    assert row['allowed_actions'] == [] and row['blocked_reason']
    for action in ('archive', 'trash'):
        response = change(client, lecture_id, action)
        assert response.status_code == 409 and response.json()['detail']['code'] == 'LECTURE_BUSY'


def test_failed_courses_can_be_organized_and_concurrent_cas_has_one_winner(system):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    with sessions() as db: db.get(Lecture, lecture_id).status = 'failed'; db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda action: change(client, lecture_id, action), ('archive', 'trash')))
    assert sorted(r.status_code for r in responses) == [200, 409]
    with sessions() as db:
        assert db.get(Lecture, lecture_id).lifecycle_revision == 1
        assert db.get(Lecture, lecture_id).status == 'failed'


def test_pagination_counts_and_cursor_validation(system):
    client, sessions, _ = system
    from datetime import datetime
    with sessions() as db:
        for index in range(5):
            db.add(Lecture(title=f'课{index}', status='completed', created_at=datetime(2026,1,1)))
        db.commit()
    first = library(client, limit=2).json()
    assert [row['id'] for row in first['items']] == [5,4]
    assert first['counts']['active'] == 5 and first['next_cursor']
    second = library(client, limit=2, cursor=first['next_cursor']).json()
    third = library(client, limit=2, cursor=second['next_cursor']).json()
    assert [r['id'] for r in second['items']+third['items']] == [3,2,1]
    assert third['next_cursor'] is None
    for params in ({'cursor':'bad'}, {'cursor':first['next_cursor']+'x'}, {'limit':0}, {'limit':101}):
        assert library(client, **params).status_code == 422
    assert library(client, 'trash', cursor=first['next_cursor']).status_code == 422
    assert library(client, 'unknown').status_code == 422


def test_archived_courses_allow_qa_practice_and_deleted_submitted_result_is_blocked(system, monkeypatch):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    monkeypatch.setattr(AgentManager, 'qa', lambda: FakeCrew('回答'))
    monkeypatch.setattr(AgentManager, 'practice', lambda: FakeCrew(practice_output()))
    assert change(client, lecture_id, 'archive').status_code == 200
    assert client.post('/api/chat', json={'lecture_id':lecture_id,'question':'为什么'}).status_code == 200
    practice = client.post('/api/practice/generate', json={'lecture_id':lecture_id}).json()
    with sessions() as db:
        db.get(Practice, practice['practice_id']).status = 'submitted'; db.commit()
    assert change(client, lecture_id, 'trash', 1).status_code == 200
    assert client.post('/api/chat', json={'lecture_id':lecture_id,'question':'为什么'}).status_code == 404
    assert client.post('/api/practice/generate', json={'lecture_id':lecture_id}).status_code == 404
    answers = [{'question_id':q['id'],'answer':'A'} for q in practice['questions']]
    assert client.post('/api/practice/submit', json={'practice_id':practice['practice_id'],'answers':answers}).status_code == 404


@pytest.mark.parametrize('operation', ['chat', 'practice', 'profile'])
def test_model_call_does_not_lock_delete_and_late_writes_are_rejected(system, monkeypatch, operation):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    if operation == 'profile':
        with sessions() as db:
            db.add(ChatHistory(lecture_id=lecture_id, question='Q',answer='A'));db.commit()
    def delete_during_call(_inputs):
        assert change(client, lecture_id, 'trash').status_code == 200
        if operation == 'chat': return '迟到回答'
        if operation == 'practice': return practice_output()
        return {'mastered':['迟到知识'],'weak':[],'misconceptions':[], 'learning_style':'',
                'preferred_examples':'','difficulty':'','teaching_speed':''}
    monkeypatch.setattr(AgentManager, {'chat':'qa','practice':'practice','profile':'profile'}[operation],
                        lambda: FakeCrew(handler=delete_during_call))
    if operation == 'profile':
        with sessions() as db: ProfileService.update(db, lecture_id)
    else:
        url = '/api/chat' if operation == 'chat' else '/api/practice/generate'
        response = client.post(url,json={'lecture_id':lecture_id,'question':'Q'} if operation=='chat' else {'lecture_id':lecture_id})
        assert response.status_code == 404
    with sessions() as db:
        assert db.query(ChatHistory).count() == int(operation == 'profile')
        assert db.query(Practice).count() == 0 and db.query(StudentProfile).count() == 0


def test_grading_claim_blocks_delete_until_finished(system, monkeypatch):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    monkeypatch.setattr(AgentManager,'practice',lambda:FakeCrew(practice_output()))
    generated = client.post('/api/practice/generate',json={'lecture_id':lecture_id}).json()
    entered, release = threading.Event(), threading.Event()
    def grade(inputs):
        import json
        entered.set(); assert release.wait(5)
        return {'questions':[{'question_id':a['question_id'],'score':90,'explanation':'模拟'}
                             for a in json.loads(inputs['student_answers'])], 'explanation':'模拟'}
    monkeypatch.setattr(AgentManager,'evaluate',lambda:FakeCrew(handler=grade))
    body={'practice_id':generated['practice_id'],'answers':[{'question_id':q['id'],'answer':'A'} for q in generated['questions']]}
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(client.post,'/api/practice/submit',json=body)
        try:
            assert entered.wait(5)
            assert change(client,lecture_id,'trash').status_code == 409
        finally: release.set()
        assert future.result(timeout=5).status_code == 200
    assert change(client,lecture_id,'trash').status_code == 200


def test_deleted_course_never_replays_terminal_task_body(system):
    client, sessions, directory=system
    lecture_id=make_lecture(sessions,directory)
    journal=TaskStore.for_sessions(sessions)
    journal.create('terminal',{'prompt':'synthetic'},'')
    with sessions() as db:
        db.add(GenerationTask(id='terminal',lecture_id=lecture_id,status='completed'));db.commit()
    ProgressStore.create('terminal',journal=journal)
    ProgressStore.push('terminal',{'type':'result','data':{'id':lecture_id,'markdown':'synthetic-private-body'}})
    ProgressStore.push_done('terminal')
    assert change(client,lecture_id,'archive').status_code == 200
    assert 'synthetic-private-body' in client.get('/api/lecture/stream/terminal').text
    assert change(client,lecture_id,'trash',1).status_code == 200
    assert client.get('/api/lecture/tasks/terminal').status_code == 404
    stream=client.get('/api/lecture/stream/terminal').text
    assert 'synthetic-private-body' not in stream and '"type"' in stream and 'error' in stream
    assert journal.get('terminal') is not None


def test_deleted_course_is_not_republished_by_recovery(system):
    client,sessions,directory=system
    lecture_id=make_lecture(sessions,directory)
    journal=TaskStore.for_sessions(sessions)
    journal.create('reconcile',{'prompt':'synthetic','pdf_name':''},'')
    with sessions() as db:
        db.add(GenerationTask(id='reconcile',lecture_id=lecture_id,status='completed'));db.commit()
    assert change(client,lecture_id,'trash').status_code == 200
    from backend.services.lecture_service import LectureService
    asyncio.run(LectureService.recover())
    assert not any(event['type']=='result' for event in journal.get('reconcile')['events'])
    with sessions() as db: assert db.query(Lecture).count()==1


def test_business_migration_backups_old_data_and_is_repeatable(tmp_path):
    path=tmp_path/'old.db';engine=create_engine(f'sqlite:///{path}')
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE lectures (id INTEGER PRIMARY KEY,title TEXT,prompt TEXT,markdown_path TEXT,pdf_path TEXT,created_at DATETIME)'))
        conn.execute(text("INSERT INTO lectures(id,title) VALUES(7,'旧课')"))
        conn.execute(text('CREATE TABLE settings (id INTEGER PRIMARY KEY,api_key TEXT,model_name VARCHAR(128),use_local_model BOOLEAN)'))
        conn.execute(text("INSERT INTO settings VALUES (1,'old-router','google/gemini-2.5-pro',0),(2,'','llama3.2',1)"))
    init_database(engine); init_database(engine)
    with engine.connect() as conn:
        assert conn.execute(text('SELECT id,title,archived_at,deleted_at,lifecycle_revision,review_warning,source_type,source_agent FROM lectures')).one()==(7,'旧课',None,None,0,None,'web',None)
        assert conn.execute(text('SELECT version,length(checksum) FROM schema_migrations ORDER BY version')).all()==[(1,64),(2,64),(3,64),(4,64),(5,64),(6,64)]
        assert conn.execute(text('SELECT provider,model_name,api_key FROM settings ORDER BY id')).all()==[
            ('openrouter','google/gemini-2.5-pro','old-router'),('ollama','llama3.2','')]
    backups=list(tmp_path.glob('old.db.backups/*.sqlite'))
    assert len(backups)==1
    with sqlite3.connect(backups[0]) as conn:
        assert conn.execute('SELECT id,title FROM lectures').fetchall()==[(7,'旧课')]
        assert 'deleted_at' not in {r[1] for r in conn.execute('PRAGMA table_info(lectures)')}
        assert 'provider' not in {r[1] for r in conn.execute('PRAGMA table_info(settings)')}
    with engine.begin() as conn: conn.execute(text("UPDATE schema_migrations SET checksum='tampered'"))
    with pytest.raises(RuntimeError,match='checksum'): init_database(engine)
    engine.dispose()


def test_empty_business_migration_and_interrupted_old_upgrade(tmp_path,monkeypatch):
    import backend.database.migration_runner as migrator
    engine=create_engine(f'sqlite:///{tmp_path}/empty.db')
    init_database(engine);init_database(engine)
    columns={c['name']:c for c in inspect(engine).get_columns('lectures')}
    assert not columns['lifecycle_revision']['nullable'] and str(columns['lifecycle_revision']['default'])=='0'
    assert 'idx_lectures_library' in {i['name'] for i in inspect(engine).get_indexes('lectures')}
    legacy=create_engine(f'sqlite:///{tmp_path}/interrupted.db')
    with legacy.begin() as conn:
        conn.execute(text('CREATE TABLE lectures(id INTEGER PRIMARY KEY,title TEXT,prompt TEXT,markdown_path TEXT,pdf_path TEXT,created_at DATETIME)'))
        conn.execute(text("INSERT INTO lectures(id,title) VALUES(3,'保留')"))
    directory=tmp_path/'migration';directory.mkdir()
    original=(Path(migrator.__file__).parent/'migrations/001_lecture_lifecycle.sql').read_text()
    script=directory/'001_lecture_lifecycle.sql';script.write_text(original+'\nINVALID SQL;\n')
    monkeypatch.setattr(migrator,'MIGRATIONS_DIR',directory)
    with pytest.raises(Exception): init_database(legacy)
    assert 'archived_at' not in {c['name'] for c in inspect(legacy).get_columns('lectures')}
    script.write_text(original);init_database(legacy)
    with legacy.connect() as conn: assert conn.execute(text('SELECT title FROM lectures')).scalar_one()=='保留'
    engine.dispose();legacy.dispose()


def test_existing_wrong_column_definition_is_not_silently_accepted(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path}/wrong.db')
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE lectures(id INTEGER PRIMARY KEY,title TEXT,prompt TEXT,markdown_path TEXT,pdf_path TEXT,created_at DATETIME,archived_at TEXT)'))
    with pytest.raises(RuntimeError,match='archived_at'): init_database(engine)
    engine.dispose()


def test_library_rows_and_counts_share_one_sqlite_snapshot(system):
    from sqlalchemy import event
    client, sessions, directory = system
    first = make_lecture(sessions, directory)
    make_lecture(sessions, directory)
    engine = sessions.kw['bind']
    with engine.connect() as connection:
        connection.exec_driver_sql('PRAGMA journal_mode=WAL')
    changed = False
    def after_counts(connection, cursor, statement, parameters, context, executemany):
        nonlocal changed
        if not changed and statement.startswith('SELECT sum(CASE'):
            changed = True
            assert change(client, first, 'trash').status_code == 200
    event.listen(engine, 'after_cursor_execute', after_counts)
    try:
        snapshot = library(client).json()
    finally:
        event.remove(engine, 'after_cursor_execute', after_counts)
    assert changed and snapshot['counts']['active'] == 2
    assert len(snapshot['items']) == 2
    assert library(client).json()['counts']['active'] == 1


def test_archived_and_trash_pagination_use_lifecycle_time(system):
    from datetime import datetime, timedelta
    client, sessions, directory = system
    ids = [make_lecture(sessions, directory) for _ in range(3)]
    with sessions() as db:
        for offset, lecture_id in enumerate(reversed(ids)):
            row = db.get(Lecture, lecture_id)
            row.archived_at = datetime(2026, 1, 1) + timedelta(days=offset)
        db.commit()
    first = library(client, 'archived', limit=1).json()
    assert first['items'][0]['id'] == ids[0]
    second = library(client, 'archived', limit=1, cursor=first['next_cursor']).json()
    assert second['items'][0]['id'] == ids[1] and second['counts']['archived'] == 3
    for lecture_id in reversed(ids): assert change(client, lecture_id, 'trash').status_code == 200
    first = library(client, 'trash', limit=1).json()
    assert first['items'][0]['id'] == ids[0]
    assert library(client, 'trash', cursor=first['next_cursor']).json()['items'][0]['id'] == ids[1]


def test_generation_final_commit_rechecks_deleted_course_even_with_cached_identity(system, monkeypatch):
    from datetime import datetime
    from backend.services.lecture_service import LectureService
    from backend.core.model_manager import ModelManager
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory, markdown='# 原始讲义\n保留')
    journal = TaskStore.for_sessions(sessions)
    journal.create('late-generation', {'prompt':'synthetic', 'model':'test', 'local':True,
        'pdf_path':'', 'pdf_name':'', 'pdf_content':'synthetic', 'student_profile':'{}'}, '')
    with sessions() as db:
        db.add(GenerationTask(id='late-generation', lecture_id=lecture_id, status='queued'))
        db.commit()
    def model(inputs):
        # Normal lifecycle API rejects busy courses. Simulate an already-deleted
        # legacy/external row to exercise the worker's independent final guard.
        with sessions() as db:
            db.get(Lecture, lecture_id).deleted_at = datetime(2026, 10, 11)
            db.commit()
        return '# 迟到内容\n不能写回'
    monkeypatch.setattr(ModelManager, 'configure', lambda *args: None)
    monkeypatch.setattr(AgentManager, 'lecture', lambda **kwargs: FakeCrew(handler=model))
    from backend.services.lecture_service import _slots
    assert _slots.acquire(timeout=1)  # Worker entry follows the admission contract.
    LectureService._run_sync('late-generation')
    with sessions() as db:
        row = db.get(Lecture, lecture_id)
        assert row.markdown_path == str(directory/'lesson.md')
        assert db.query(Lecture).count() == 1
    assert (directory/'lesson.md').read_text() == '# 原始讲义\n保留'
    assert not (directory/'markdown'/f'{lecture_id}.md').exists()
    assert not any(event['type'] == 'result' for event in journal.get('late-generation')['events'])
    assert client.get(f'/api/lecture/{lecture_id}').status_code == 404
