"""Starts everything in one program, for the free demo on Render: see docs/RENDER_DEMO.md.

It prepares the database, and then runs the backend and the worker together, because
the free plan has one small server. On the PC they stay separate programs.

    python backend/server.py
"""

import os
import threading
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

import worker
from app.config import settings
from app.database import engine, options


def prepare_database() -> None:
    # TiDB Cloud starts without our database, and its own default sorts differently.
    name = settings.db_name
    if not name.replace("_", "").isalnum():
        raise SystemExit("DB_NAME may only have letters, numbers and _")
    server = create_engine(engine.url.set(database=""), **options)
    with server.connect() as connection:
        connection.execute(
            text(
                f"CREATE DATABASE IF NOT EXISTS `{name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
            )
        )
    server.dispose()
    command.upgrade(Config(Path(__file__).with_name("alembic.ini")), "head")


def main() -> None:
    prepare_database()
    threading.Thread(target=worker.main, name="worker", daemon=True).start()
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))


if __name__ == "__main__":
    main()
