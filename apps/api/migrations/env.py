from alembic import context
from sqlalchemy import create_engine, pool

from apps.api.app.config import database_url
from apps.api.app.inventory_model import metadata
from apps.api.app import ledger_model, operations_model  # noqa: F401


def run_migrations():
    url = database_url()
    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
