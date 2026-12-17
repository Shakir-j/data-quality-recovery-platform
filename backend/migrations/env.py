from alembic import context

from app.config import Settings
from app.database import make_engine, metadata


def migrate(connection):
    context.configure(connection=connection, target_metadata=metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


# Integration tests provide a transaction with an isolated search path.
provided = context.config.attributes.get("connection")
if provided is not None:
    migrate(provided)
else:
    engine = make_engine(Settings.load())
    try:
        with engine.connect() as conn:
            migrate(conn)
    finally:
        engine.dispose()
