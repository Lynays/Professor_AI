"""Small additive upgrade for the existing SQLite prototype; never drop data."""
from sqlalchemy import inspect, text
from backend.database.db import Base, engine
import backend.database.models  # noqa: F401


def init_database(bind=engine):
    Base.metadata.create_all(bind=bind)
    additions = {
        "lectures": {"status": "VARCHAR(20) DEFAULT 'completed'", "error": "TEXT"},
        "practice": {"status": "VARCHAR(20) DEFAULT 'generated'", "explanation": "TEXT"},
    }
    with bind.begin() as conn:
        for table, columns in additions.items():
            existing = {c["name"] for c in inspect(conn).get_columns(table)}
            for name, definition in columns.items():
                if name not in existing:
                    conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {definition}'))


if __name__ == "__main__":
    init_database()
