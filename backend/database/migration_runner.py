"""Transactional, checksummed migrations for the business SQLite database."""
from datetime import datetime, UTC
import hashlib
from pathlib import Path
import re
import sqlite3
import uuid

from sqlalchemy import inspect, text

MIGRATIONS_DIR = Path(__file__).with_name('migrations')
ADDITIVE_COLUMNS = {
    1: {'lectures': {'archived_at', 'deleted_at', 'lifecycle_revision'}},
    2: {'settings': {'provider'}},
    3: {'lectures': {'review_warning'}},
    4: {'chat_history': {'section_id', 'visual_context'}},
    6: {'lectures': {'source_type', 'source_agent'}},
}


def migration_plan(connection):
    paths = sorted(MIGRATIONS_DIR.glob('[0-9][0-9][0-9]_*.sql'))
    versions = [int(p.name.split('_', 1)[0]) for p in paths]
    if not paths or versions != list(range(1, len(paths)+1)):
        raise RuntimeError('Business migration versions must be contiguous')
    applied = {}
    if inspect(connection).has_table('schema_migrations'):
        applied = dict(connection.execute(text('SELECT version,checksum FROM schema_migrations')).all())
    if set(applied) - set(versions):
        raise RuntimeError('Unknown business migration version')
    for path, version in zip(paths, versions):
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        if version in applied and applied[version] != checksum:
            raise RuntimeError(f'Business migration checksum mismatch: {version}')
    if sorted(applied) != list(range(1, len(applied)+1)):
        raise RuntimeError('Business migration prerequisite missing')
    return paths, applied


def backup_before_upgrade(connection):
    """SQLite's backup API includes committed WAL data in a consistent snapshot."""
    database = connection.engine.url.database
    if not database or database == ':memory:':
        return None
    directory = Path(database).resolve().with_name(Path(database).name+'.backups')
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = directory/(datetime.now(UTC).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex+'.sqlite')
    try:
        with sqlite3.connect(target) as destination:
            connection.connection.driver_connection.backup(destination)
        target.chmod(0o600)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target


def _validate_lifecycle_schema(connection):
    columns = {column['name']: column for column in inspect(connection).get_columns('lectures')}
    for name in ('archived_at', 'deleted_at'):
        column = columns.get(name)
        if not column or str(column['type']).upper() != 'DATETIME' or not column['nullable'] or column['default'] is not None:
            raise RuntimeError(f'Invalid business migration column: {name}')
    revision = columns.get('lifecycle_revision')
    if (not revision or str(revision['type']).upper() != 'INTEGER' or revision['nullable']
            or str(revision['default']).strip('()\'" ') != '0'):
        raise RuntimeError('Invalid business migration column: lifecycle_revision')
    indexes = {index['name']: index for index in inspect(connection).get_indexes('lectures')}
    index = indexes.get('idx_lectures_library')
    if not index or index['column_names'] != ['deleted_at', 'archived_at', 'created_at', 'id']:
        raise RuntimeError('Invalid business migration index: idx_lectures_library')


def _validate_settings_schema(connection):
    columns = {column['name']: column for column in inspect(connection).get_columns('settings')}
    provider = columns.get('provider')
    if (not provider or str(provider['type']).upper() != 'VARCHAR(20)'
            or not provider['nullable'] or provider['default'] is not None):
        raise RuntimeError('Invalid business migration column: provider')


def _validate_chat_schema(connection):
    columns = {column['name']: column for column in inspect(connection).get_columns('chat_history')}
    for name, expected in [('section_id', 'INTEGER'), ('visual_context', 'TEXT')]:
        column = columns.get(name)
        if not column or str(column['type']).upper() != expected or not column['nullable'] or column['default'] is not None:
            raise RuntimeError(f'Invalid business migration column: {name}')


def _validate_lecture_review_schema(connection):
    warning = next((column for column in inspect(connection).get_columns('lectures')
                    if column['name'] == 'review_warning'), None)
    if not warning or str(warning['type']).upper() != 'TEXT' or not warning['nullable'] or warning['default'] is not None:
        raise RuntimeError('Invalid business migration column: review_warning')


def _validate_chat_requests(connection):
    inspector = inspect(connection)
    pk = inspector.get_pk_constraint('chat_requests')['constrained_columns']
    columns = {c['name']: (str(c['type']).upper(), c['nullable']) for c in inspector.get_columns('chat_requests')}
    expected = {'lecture_id': ('INTEGER', False), 'request_id': ('VARCHAR(128)', False),
                'digest': ('VARCHAR(64)', False), 'owner': ('VARCHAR(32)', True),
                'lease_until': ('FLOAT', True), 'chat_id': ('INTEGER', True)}
    if pk != ['lecture_id', 'request_id'] or any(columns.get(k) != v for k, v in expected.items()):
        raise RuntimeError('Invalid business migration table: chat_requests')


def _validate_lecture_source_schema(connection):
    columns = {column['name']: column for column in inspect(connection).get_columns('lectures')}
    source_type = columns.get('source_type')
    if (not source_type or str(source_type['type']).upper() != 'VARCHAR(20)' or source_type['nullable']
            or str(source_type['default']).strip('()\'" ') != 'web'):
        raise RuntimeError('Invalid business migration column: source_type')
    source_agent = columns.get('source_agent')
    if (not source_agent or str(source_agent['type']).upper() != 'VARCHAR(64)'
            or not source_agent['nullable'] or source_agent['default'] is not None):
        raise RuntimeError('Invalid business migration column: source_agent')


SCHEMA_VALIDATORS = {1: _validate_lifecycle_schema, 2: _validate_settings_schema, 3: _validate_lecture_review_schema,
                     4: _validate_chat_schema, 5: _validate_chat_requests, 6: _validate_lecture_source_schema}


def apply_migrations(connection):
    paths, applied = migration_plan(connection)
    connection.execute(text('''CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)'''))
    for version, path in enumerate(paths, start=1):
        if version in applied:
            SCHEMA_VALIDATORS[version](connection)
            continue
        script = path.read_text()
        statement = ''
        for line in script.splitlines(keepends=True):
            statement += line
            if not sqlite3.complete_statement(statement):
                continue
            # Fresh ORM tables already have the columns. Validate their exact definition
            # below; this skip is restricted to recognized additive column statements.
            addition = re.fullmatch(r'\s*ALTER TABLE (\w+) ADD COLUMN (\w+) .+;\s*', statement, re.S)
            already_exists = False
            if addition:
                table, name = addition.groups()
                if name in ADDITIVE_COLUMNS.get(version, {}).get(table, set()):
                    already_exists = any(column['name'] == name for column in inspect(connection).get_columns(table))
            if not already_exists:
                connection.exec_driver_sql(statement)
            statement = ''
        if statement.strip():
            raise RuntimeError(f'Incomplete business migration: {version}')
        SCHEMA_VALIDATORS[version](connection)
        connection.execute(text('INSERT INTO schema_migrations(version,checksum,applied_at) VALUES(:v,:c,:t)'),
                           {'v':version, 'c':hashlib.sha256(path.read_bytes()).hexdigest(),
                            't':datetime.now(UTC).isoformat().replace('+00:00','Z')})
