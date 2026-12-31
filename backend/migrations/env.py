"""Runs database changes with Alembic."""

from alembic import context

from app.database import engine
from app.models import Base, UtcDateTime


def render_item(type_, obj, autogen_context):
    # Keeps migrations independent of the app code, which may change later.
    if type_ == "type" and isinstance(obj, UtcDateTime):
        autogen_context.imports.add("from sqlalchemy.dialects import mysql")
        return "mysql.DATETIME(fsp=6)"
    return False


def run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


# Tests pass in a connection to the test database.
test_connection = context.config.attributes.get("connection")
if test_connection is not None:
    run(test_connection)
else:
    with engine.connect() as connection:
        run(connection)
