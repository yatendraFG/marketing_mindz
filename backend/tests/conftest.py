"""Shared test setup. Tests use their own database, never the real one."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import engine as app_engine
from app.database import get_db
from app.main import app

TEST_DATABASE = "marketmind_test"
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def migrate(connection, action, *args) -> None:
    config = Config(ALEMBIC_INI)
    config.attributes["connection"] = connection
    action(config, *args)
    connection.commit()


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(app_engine.url.set(database=TEST_DATABASE))
    with engine.connect() as connection:
        # Tables are wiped below, so make sure this really is the test database.
        assert connection.exec_driver_sql("SELECT DATABASE()").scalar() == TEST_DATABASE
        migrate(connection, command.upgrade, "head")
        migrate(connection, command.downgrade, "base")
        migrate(connection, command.upgrade, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(test_engine):
    """A database session whose changes are undone after each test."""
    with test_engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture
def browser(db):
    """Returns a function that opens a new browser with its own cookies."""
    app.dependency_overrides[get_db] = lambda: db
    yield lambda: TestClient(app)
    app.dependency_overrides.clear()
