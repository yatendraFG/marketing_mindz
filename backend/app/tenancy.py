"""Keeps every company's data separate.

MySQL cannot do this by itself, so the session used by the API does:

- Reads, updates and deletes on company data only ever reach the rows of the
  signed-in user's company, even if a query forgets to say so.
- Without a known company, such a query stops with an error.
- New rows get the company filled in, and cannot be given to another one.

Finding out which company a user belongs to has to look across companies.
Such a query says so openly with execution_options=ALL_COMPANIES.
"""

from sqlalchemy import TextClause, event, false
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria
from sqlalchemy.sql import visitors

from app.models import Base, CompanyOwned

ALL_COMPANIES = {"all_companies": True}


class CompanyIsolationError(Exception):
    """A programming mistake that could have mixed up companies' data."""


class CompanySession(Session):
    """The database session for the API."""

    @property
    def company_id(self) -> int | None:
        return self.info.get("company_id")

    def enter_company(self, company_id: int) -> None:
        """Limits this session to one company, for the rest of the request."""
        if self.company_id not in (None, company_id):
            raise CompanyIsolationError("The session already belongs to a company")
        self.info["company_id"] = company_id


def _company_tables() -> set:
    return {
        mapper.local_table
        for mapper in Base.registry.mappers
        if issubclass(mapper.class_, CompanyOwned)
    }


def _contains_raw_sql(statement) -> bool:
    # Even a raw fragment such as "1=1 OR 1=1" could undo the company filter.
    return any(
        isinstance(element, TextClause)
        or (getattr(element, "is_literal", False) and element.name != "*")
        for element in visitors.iterate(statement)
    )


def _uses_company_data(statement) -> bool:
    tables = _company_tables()
    return any(
        element in tables or getattr(element, "table", None) in tables
        for element in visitors.iterate(statement)
    )


@event.listens_for(CompanySession, "do_orm_execute")
def _limit_to_company(state: ORMExecuteState) -> None:
    # A column load only refreshes an object that was already allowed.
    if state.execution_options.get("all_companies") or state.is_column_load:
        return
    if _contains_raw_sql(state.statement):
        raise CompanyIsolationError("Raw SQL cannot be limited to one company")

    company_id = state.session.info.get("company_id")
    if _uses_company_data(state.statement):
        if company_id is None:
            raise CompanyIsolationError("Company data was requested without a company")
        if state.is_insert or not state.is_orm_statement:
            raise CompanyIsolationError("This kind of query cannot be limited")

    if not state.is_orm_statement or state.is_insert:
        return

    # Applied to every query, so nothing leaks even if the check above missed it.
    if company_id is None:
        limit = with_loader_criteria(
            CompanyOwned, lambda cls: false(), include_aliases=True
        )
    else:
        limit = with_loader_criteria(
            CompanyOwned,
            lambda cls: cls.company_id == company_id,
            include_aliases=True,
        )
    state.statement = state.statement.options(limit)


@event.listens_for(CompanySession, "before_flush")
def _check_changes(session: CompanySession, flush_context, instances) -> None:
    for row in session.new | session.dirty:
        if not isinstance(row, CompanyOwned):
            continue
        if row.company_id is None:
            row.company_id = session.company_id
        if row.company_id != session.company_id:
            raise CompanyIsolationError("A row belongs to a different company")
