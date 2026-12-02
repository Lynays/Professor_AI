"""Small additive upgrade for the existing SQLite prototype; never drop data."""
from sqlalchemy import inspect, text
from backend.database.db import Base, engine
from backend.database.migration_runner import migration_plan, backup_before_upgrade, apply_migrations
import backend.database.models  # noqa: F401


def init_database(bind=engine):
    additions = {
        "lectures": {"status": "VARCHAR(20) DEFAULT 'completed'", "error": "TEXT"},
        "practice": {"status": "VARCHAR(20) DEFAULT 'generated'", "explanation": "TEXT"},
    }
    if bind.dialect.name != 'sqlite':
        raise RuntimeError('Business migrations currently require SQLite')
    with bind.connect() as conn:
        paths, applied = migration_plan(conn)
        has_data = bool(inspect(conn).get_table_names())
        conn.rollback()
        if len(applied) < len(paths) and has_data:
            backup_before_upgrade(conn)
        conn.exec_driver_sql('BEGIN IMMEDIATE')
        try:
            Base.metadata.create_all(bind=conn)
            for table, columns in additions.items():
                existing = {c["name"] for c in inspect(conn).get_columns(table)}
                for name, definition in columns.items():
                    if name not in existing:
                        conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {definition}'))
            apply_migrations(conn)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


if __name__ == "__main__":
    init_database()
