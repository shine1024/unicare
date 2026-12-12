from sqlalchemy import text

from .db import engine, metadata

REVISION = 1


def migrate(db):
    with db.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(707631312)"))
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS orchestrator_schema (revision integer PRIMARY KEY)"
        ))
        current = connection.execute(text("SELECT revision FROM orchestrator_schema")).scalar_one_or_none()
        if current is None:
            metadata.create_all(connection, checkfirst=False)
            connection.execute(text("INSERT INTO orchestrator_schema VALUES (:value)"), {"value": REVISION})
        elif current != REVISION:
            raise RuntimeError("Unsupported Orchestrator schema revision")


if __name__ == "__main__":
    db = engine()
    try:
        migrate(db)
    finally:
        db.dispose()
