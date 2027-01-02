"""Shared test setup. Tests use their own database, never the real one."""

import itertools
import os
from pathlib import Path

# Tests never ask a real AI or search, whatever .env says. This comes before app.
os.environ |= {"AI_MODE": "mock", "GEMINI_API_KEY": "", "TAVILY_API_KEY": ""}
os.environ |= {"SOCIAL_MODE_DEFAULT": "mock", "BUFFER_API_KEY": ""}
os.environ |= {"BUFFER_CLIENT_ID": "", "BUFFER_CLIENT_SECRET": ""}
os.environ |= {"META_APP_ID": "", "META_APP_SECRET": "", "META_CONFIG_ID": ""}
os.environ |= {"META_REDIRECT_URL": "", "META_APP_IS_LIVE": "false"}
os.environ |= {"BUFFER_REDIRECT_URL": "", "TOKEN_ENCRYPTION_KEY": ""}
os.environ |= {"BUFFER_COMPANY_ID": "", "BREVO_API_KEY": "", "MAIL_FROM": ""}

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine as app_engine
from app.database import get_db
from app.main import app
from app.models import Company, Membership, User
from app.security import hash_password
from app.tenancy import CompanySession

# Two runs at the same moment need two databases: see "Tests" in CLAUDE.md.
TEST_DATABASE = os.environ.get("TEST_DATABASE", "marketmind_test")
assert TEST_DATABASE in ("marketmind_test", "marketmind_test_2")  # they are wiped
PASSWORD = "correct-horse-battery"
PASSWORD_HASH = hash_password(PASSWORD)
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


@pytest.fixture(autouse=True)
def storage_dir(tmp_path, monkeypatch):
    """Tests never touch the real uploaded documents."""
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage")
    return settings.storage_dir


@pytest.fixture
def connection(test_engine):
    """A connection whose changes are all undone after the test."""
    with test_engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def db(connection):
    """Sees all companies, so that tests can prepare and inspect data."""
    with Session(connection, join_transaction_mode="create_savepoint") as session:
        yield session


@pytest.fixture
def new_app_session(connection):
    """Opens sessions like the ones the API uses, limited to one company."""
    return lambda: CompanySession(
        connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest.fixture
def browser(new_app_session):
    """Returns a function that opens a new browser with its own cookies."""

    def session_per_request():
        with new_app_session() as session:
            yield session

    app.dependency_overrides[get_db] = session_per_request
    yield lambda: TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def sign_in(browser, db):
    """Returns a function that creates a user and signs them in.

    Without a role the user is a Super Admin.
    """

    def create(role=None, company=None, email=None):
        email = email or f"user{next(numbers)}@example.com"
        user = User(
            email=email,
            full_name=email.split("@")[0],
            password_hash=PASSWORD_HASH,
            is_super_admin=role is None,
        )
        db.add(user)
        db.flush()
        if role is not None:
            db.add(Membership(company_id=company.id, user_id=user.id, role=role))
        db.commit()
        client = browser()
        response = client.post(
            "/api/auth/login", json={"email": email, "password": PASSWORD}
        )
        assert response.status_code == 200
        client.user_id = user.id
        return client

    numbers = itertools.count(1)
    return create


@pytest.fixture
def two_companies(db):
    companies = Company(name="First"), Company(name="Second")
    db.add_all(companies)
    db.commit()
    return companies
