"""MySQL connection."""

import logging
import ssl
from collections.abc import Iterator

import certifi
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app import tidb
from app.config import settings
from app.tenancy import CompanySession

logger = logging.getLogger(__name__)

options = {
    "pool_pre_ping": True,  # replaces connections that MySQL has closed
    "connect_args": {"connect_timeout": 5},
    "hide_parameters": True,  # keeps personal data out of error messages
}
if settings.db_kind == "tidb":
    options |= {
        "pool_recycle": 300,  # it closes connections that do nothing for longer
        # After waiting for a lock, we must see what the other one has saved.
        "isolation_level": "READ COMMITTED",
        # Over the internet: encrypted, and only with the real server.
        "connect_args": {
            "connect_timeout": 20,  # it sleeps when nobody uses it
            "ssl": ssl.create_default_context(cafile=certifi.where()),
        },
    }

engine = create_engine(
    URL.create(
        "mysql+pymysql",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
        query={"charset": "utf8mb4"},
    ),
    **options,
)
if settings.db_kind == "tidb":
    tidb.use_on(engine)


def get_db() -> Iterator[CompanySession]:
    """Gives each request its own session. Unsaved changes are undone."""
    with CompanySession(engine, expire_on_commit=False) as session:
        yield session


def database_is_connected() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as error:
        # Only the error type is logged, so no connection details leak.
        logger.warning("MySQL check failed: %s", type(error).__name__)
        return False
