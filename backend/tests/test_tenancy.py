"""Tries to reach another company's data in every way the code could."""

import pytest
from sqlalchemy import (
    delete,
    func,
    insert,
    literal,
    literal_column,
    select,
    text,
    union_all,
    update,
)
from sqlalchemy.orm import aliased

from app.models import (
    Audience,
    AuditLog,
    Base,
    BrandGuidelines,
    BusinessProfile,
    CompanyOwned,
    Competitor,
    Membership,
    MarketingGoal,
    Objective,
    Product,
    ProductKind,
    Role,
    User,
)
from app.tenancy import ALL_COMPANIES, CompanyIsolationError


@pytest.fixture
def setup(db, two_companies):
    """One audit entry per company, plus one that belongs to the platform."""
    first, second = two_companies
    entries = [
        AuditLog(company_id=first.id, action="mine"),
        AuditLog(company_id=second.id, action="theirs"),
        AuditLog(company_id=None, action="platform"),
    ]
    db.add_all(entries)
    db.commit()
    return first.id, second.id, entries[1].id


@pytest.fixture
def session(new_app_session, setup):
    with new_app_session() as session:
        session.enter_company(setup[0])
        yield session


def all_actions(db):
    db.expire_all()
    return set(db.scalars(select(AuditLog.action)))


def test_every_table_with_a_company_is_protected():
    for mapper in Base.registry.mappers:
        if "company_id" in mapper.local_table.columns:
            assert issubclass(mapper.class_, CompanyOwned), mapper.class_


other = aliased(AuditLog)
READS = {
    "rows": select(AuditLog.action),
    "objects": select(AuditLog),
    "alias": select(other.action),
    "subquery": select(select(AuditLog.action).subquery().c.action),
    "cte": select(select(AuditLog.action).cte().c.action),
    "union": union_all(select(AuditLog.action), select(other.action)),
    "or true": select(AuditLog.action).where((AuditLog.id > 0) | literal(True)),
}


@pytest.mark.parametrize("name", READS)
def test_reads_return_only_our_own_rows(session, name):
    found = {getattr(row, "action", row) for row in session.scalars(READS[name])}
    assert found == {"mine"}


def test_counts_joins_and_lookups_by_id_are_limited(session, setup, db):
    _, second, their_entry = setup
    user = User(email="them@example.com", full_name="Them", password_hash="x")
    db.add(user)
    db.flush()
    db.add(Membership(company_id=second, user_id=user.id, role=Role.VIEWER))
    db.commit()

    assert session.scalar(select(func.count()).select_from(AuditLog)) == 1
    assert session.get(AuditLog, their_entry) is None
    joined = select(User.email).join(Membership, Membership.user_id == User.id)
    assert session.scalars(joined).all() == []
    exists = select(User.email).where(
        select(Membership.id).where(Membership.user_id == User.id).exists()
    )
    assert session.scalars(exists).all() == []


def test_updates_and_deletes_cannot_touch_other_companies(session, setup, db):
    session.execute(update(AuditLog).values(action="changed"))
    session.commit()
    assert all_actions(db) == {"changed", "theirs", "platform"}

    session.execute(delete(AuditLog))
    session.execute(delete(AuditLog).where(AuditLog.id == setup[2]))
    session.commit()
    assert all_actions(db) == {"theirs", "platform"}


def test_new_rows_get_our_company(session, setup, db):
    session.add(AuditLog(action="new"))
    session.commit()
    saved = db.scalar(select(AuditLog.company_id).where(AuditLog.action == "new"))
    assert saved == setup[0]


def test_rows_cannot_be_given_to_another_company(session, setup):
    session.add(AuditLog(company_id=setup[1], action="planted"))
    with pytest.raises(CompanyIsolationError):
        session.flush()
    session.rollback()

    mine = session.scalar(select(AuditLog))
    mine.company_id = setup[1]
    with pytest.raises(CompanyIsolationError):
        session.flush()


@pytest.mark.parametrize(
    "statement",
    [
        text("SELECT action FROM audit_log"),
        select(AuditLog.__table__),
        delete(AuditLog.__table__),
        insert(AuditLog).values(company_id=1, action="x"),
        select(AuditLog).from_statement(text("SELECT * FROM audit_log")),
        select(AuditLog).where(text("1=1 OR 1=1")),
        select(AuditLog).where(literal_column("1=1 OR 1=1")),
        select(User).where(text("id IN (SELECT user_id FROM memberships)")),
    ],
    ids=[
        "raw sql",
        "table select",
        "table delete",
        "insert",
        "from raw sql",
        "raw condition",
        "raw column",
        "raw subquery",
    ],
)
def test_queries_that_cannot_be_limited_are_refused(session, statement):
    with pytest.raises(CompanyIsolationError):
        session.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        *READS.values(),
        select(User).join(Membership, Membership.user_id == User.id),
        select(User).where(select(Membership.id).exists()),
        update(AuditLog).values(action="x"),
        delete(AuditLog),
    ],
)
def test_without_a_company_such_queries_stop(new_app_session, setup, statement):
    with new_app_session() as session, pytest.raises(CompanyIsolationError):
        session.execute(statement)


def test_a_session_cannot_switch_company(session, setup):
    session.enter_company(setup[0])  # the same one again is fine
    with pytest.raises(CompanyIsolationError):
        session.enter_company(setup[1])


def test_looking_across_companies_must_be_asked_for(session):
    query = select(AuditLog.action)
    found = session.scalars(query, execution_options=ALL_COMPANIES).all()
    assert set(found) == {"mine", "theirs", "platform"}
    assert session.scalars(query).all() == ["mine"]


def test_companies_see_only_their_own_audit_log(sign_in, two_companies):
    first = sign_in(Role.COMPANY_ADMIN, two_companies[0], "one@example.com")
    second = sign_in(Role.COMPANY_ADMIN, two_companies[1], "two@example.com")

    for client, name in ((first, "one"), (second, "two")):
        entries = client.get("/api/audit-log").json()
        assert [(e["action"], e["user_name"]) for e in entries] == [("login", name)]


def test_older_audit_entries_come_page_by_page(sign_in, two_companies, db):
    client = sign_in(Role.COMPANY_ADMIN, two_companies[0])
    db.add_all(
        AuditLog(company_id=two_companies[0].id, action=f"a{n}") for n in range(4)
    )
    db.commit()

    page = client.get("/api/audit-log?limit=3").json()
    rest = client.get(f"/api/audit-log?before_id={page[-1]['id']}").json()
    assert [e["action"] for e in page + rest] == ["a3", "a2", "a1", "a0", "login"]
    assert client.get("/api/audit-log?limit=1000").status_code == 422


COMPANY_KNOWLEDGE = {
    BusinessProfile: {"about": "text"},
    BrandGuidelines: {"voice": "text"},
    Product: {"kind": ProductKind.SERVICE, "name": "text"},
    Audience: {"name": "text"},
    Objective: {"description": "text"},
    MarketingGoal: {"description": "text"},
    Competitor: {"name": "text"},
}


@pytest.mark.parametrize("model", COMPANY_KNOWLEDGE)
def test_company_knowledge_stays_private(new_app_session, setup, db, model):
    first_id, second_id, _ = setup
    values = COMPANY_KNOWLEDGE[model]
    mine = model(company_id=first_id, **values)
    theirs = model(company_id=second_id, **values)
    db.add_all([mine, theirs])
    db.commit()

    mine_id, theirs_id = mine.id, theirs.id
    db.commit()

    with new_app_session() as session:
        session.enter_company(first_id)
        assert [row.id for row in session.scalars(select(model))] == [mine_id]
        assert session.get(model, theirs_id) is None
        session.execute(update(model).values(version=99))
        session.execute(delete(model))
        session.commit()

    db.expire_all()
    assert db.scalars(select(model)).all() == [theirs]
    assert theirs.version == 1
