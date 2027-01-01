"""Lets the app use TiDB Cloud, which speaks MySQL but is not the same everywhere.

Only for the demo on the internet (DB_KIND=tidb). The PC uses real MySQL. Three
things are written differently, in the SQL itself, so nothing else needs to know:

- TiDB does not have our collation for emails. They are saved in lower case, so an
  exact comparison finds the same ones.
- It cannot lock a row only for reading, so the row is locked completely.
- IDs must go up everywhere, because "the newest" is often the highest ID.

CHECK rules are switched off there. The backend checks the same things itself.
Source: https://docs.pingcap.com/tidb/stable/mysql-compatibility/
"""

import re

from sqlalchemy import Engine, event

LOCK_FOR_READING = re.compile(r"(LOCK IN SHARE MODE|FOR SHARE)\s*$")


def translate(statement: str) -> str:
    """Values are never part of a statement, so only our own SQL is changed."""
    statement = LOCK_FOR_READING.sub("FOR UPDATE", statement)
    if statement.lstrip().startswith("CREATE TABLE"):
        statement = statement.replace("utf8mb4_0900_as_ci", "utf8mb4_bin")
        if "AUTO_INCREMENT" in statement:
            statement = f"{statement.rstrip()} AUTO_ID_CACHE 1"
    return statement


def use_on(engine: Engine) -> None:
    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def before(connection, cursor, statement, parameters, context, executemany):
        return translate(statement), parameters
