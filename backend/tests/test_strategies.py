"""The rules for approving a strategy."""

import ast
import threading
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from app import models
from app.config import settings
from app.models import (
    AuditLog,
    Base,
    Company,
    ReviewAction,
    Strategy,
    StrategyItem,
    StrategyReview,
    StrategySection,
    StrategyStatus,
    User,
)
from app.strategies import approved_strategy, decide, open_for_editing
from app.tenancy import CompanySession

A = ReviewAction
S = StrategyStatus
APP = Path(__file__).resolve().parents[1]

# The approved rules, written out separately from the code on purpose.
ALLOWED = {
    (S.DRAFT, A.SUBMITTED): S.IN_REVIEW,
    (S.REVISION_REQUESTED, A.SUBMITTED): S.IN_REVIEW,
    (S.IN_REVIEW, A.APPROVED): S.APPROVED,
    (S.IN_REVIEW, A.REJECTED): S.REJECTED,
    (S.IN_REVIEW, A.REVISION_REQUESTED): S.REVISION_REQUESTED,
}


@pytest.fixture
def user(db):
    user = User(email="anna@example.com", full_name="Anna", password_hash="x")
    db.add(user)
    db.commit()
    return user.id


@pytest.fixture
def add(db, two_companies, user):
    """Returns a function that saves a strategy with two items."""

    def create(status=S.DRAFT, company=0, **values):
        values = {"months": 3, "title": "Plan", "is_sample": True} | values
        company_id = two_companies[company].id
        strategy = Strategy(
            company_id=company_id, status=status, requested_by_id=user, **values
        )
        db.add(strategy)
        db.flush()
        db.add_all(
            StrategyItem(
                company_id=company_id,
                strategy_id=strategy.id,
                position=position,
                section=StrategySection.GROWTH,
                title=f"Item {position}",
                text="Text",
                reasoning="Reason",
                evidence=[{"kind": "document", "label": "Prices.pdf, Page 2"}],
            )
            for position in (1, 2)
        )
        db.commit()
        return strategy.id

    return create


@pytest.fixture
def session(new_app_session, two_companies):
    with new_app_session() as session:
        session.enter_company(two_companies[0].id)
        yield session


def status_of(db, strategy_id):
    db.expire_all()
    status = db.get(Strategy, strategy_id).status
    db.commit()  # the sessions share one connection, so take turns
    return status


def refused(code, function, session, *args):
    with pytest.raises(HTTPException) as error:
        function(session, *args)
    session.rollback()  # as at the end of a request
    assert error.value.status_code == code
    return error.value.detail


# Decisions


@pytest.mark.parametrize("action", A)
@pytest.mark.parametrize("before", S)
def test_every_decision_in_every_status(session, add, db, user, before, action):
    strategy_id = add(before)
    args = (session, None, strategy_id, 1, action, user, "Shorter, please")
    after = ALLOWED.get((before, action))
    if after is None:
        assert "not possible" in refused(409, decide, *args)
        assert status_of(db, strategy_id) is before
        assert db.scalar(select(func.count(StrategyReview.id))) == 0
        assert db.scalar(select(func.count(AuditLog.id))) == 0
    else:
        assert decide(*args).status is after
        assert status_of(db, strategy_id) is after


def test_history_says_who_decided_what_about_which_version(session, add, db, user):
    strategy_id = add()
    steps = [
        (A.SUBMITTED, None),
        (A.REVISION_REQUESTED, "  Add prices  "),
        (A.SUBMITTED, " "),
        (A.APPROVED, "Good"),
    ]
    for version, (action, comment) in enumerate(steps, 1):
        decide(session, None, strategy_id, version, action, user, comment)
    rows = db.scalars(select(StrategyReview).order_by(StrategyReview.id)).all()
    assert [(r.strategy_version, r.action, r.comment) for r in rows] == [
        (1, A.SUBMITTED, None),
        (2, A.REVISION_REQUESTED, "Add prices"),
        (3, A.SUBMITTED, None),
        (4, A.APPROVED, "Good"),
    ]
    assert {row.user_id for row in rows} == {user}
    log = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    assert [entry.action for entry in log] == [
        f"strategy_{action.value}" for action, _ in steps
    ]
    # Not the comments, only which strategy it was.
    assert all(entry.details == {"name": "Plan"} for entry in log)
    assert {entry.user_id for entry in log} == {user}


@pytest.mark.parametrize("comment", [None, "", "   "])
def test_a_request_for_changes_says_what_to_change(session, add, db, user, comment):
    strategy_id = add(S.IN_REVIEW)
    args = (session, None, strategy_id, 1, A.REVISION_REQUESTED, user, comment)
    refused(422, decide, *args)
    assert status_of(db, strategy_id) is S.IN_REVIEW


def test_a_decision_is_about_what_was_on_the_screen(session, add, db, user):
    strategy_id = add(S.IN_REVIEW)
    db.execute(update(Strategy).values(version=2, summary="Changed"))
    db.commit()
    args = (session, None, strategy_id, 1, A.APPROVED, user)
    assert "Someone else changed" in refused(409, decide, *args)
    assert status_of(db, strategy_id) is S.IN_REVIEW


def test_a_decision_needs_a_person(session, add, db):
    strategy_id = add(S.IN_REVIEW)
    with pytest.raises(DatabaseError):
        decide(session, None, strategy_id, 1, A.APPROVED, None)
    session.rollback()
    assert status_of(db, strategy_id) is S.IN_REVIEW


def test_a_new_approval_replaces_the_old_one(session, add, db, user):
    old, new, other_company = add(S.APPROVED), add(S.IN_REVIEW), add(S.APPROVED, 1)
    assert approved_strategy(session).id == old
    decide(session, None, new, 1, A.APPROVED, user)
    assert status_of(db, old) is S.REPLACED
    assert status_of(db, new) is S.APPROVED
    assert status_of(db, other_company) is S.APPROVED
    assert approved_strategy(session).id == new


@pytest.mark.parametrize("action", [A.REJECTED, A.REVISION_REQUESTED])
def test_the_approved_one_stays_when_a_new_one_is_not(session, add, user, action):
    old, new = add(S.APPROVED), add(S.IN_REVIEW)
    decide(session, None, new, 1, action, user, "No")
    assert approved_strategy(session).id == old


def test_samples_do_not_count_with_the_real_ai(session, add, user, monkeypatch):
    sample = add(S.APPROVED)
    assert approved_strategy(session).id == sample
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    assert approved_strategy(session) is None
    session.commit()
    real = add(S.IN_REVIEW, is_sample=False)
    decide(session, None, real, 1, A.APPROVED, user)
    assert approved_strategy(session).id == real
    assert session.get(Strategy, sample).status is S.REPLACED


# Editing


def test_editing_an_approved_strategy_makes_a_copy(session, add, db, user):
    old = add(S.APPROVED, summary="Summary", gaps=["location"], model="mock")
    copy = open_for_editing(session, old, 1, user)
    copy.title = "New plan"
    session.commit()
    new = copy.id
    assert new != old
    db.expire_all()
    before, after = db.get(Strategy, old), db.get(Strategy, new)
    assert (before.status, before.title, before.version) == (S.APPROVED, "Plan", 1)
    assert (after.status, after.title) == (S.DRAFT, "New plan")
    assert after.based_on_id == old
    for field in ("months", "summary", "gaps", "model", "is_sample", "company_id"):
        assert getattr(after, field) == getattr(before, field), field

    def items(strategy_id):
        columns = [
            column
            for column in StrategyItem.__table__.columns
            if column.name not in ("id", "strategy_id")
        ]
        query = select(*columns).where(StrategyItem.strategy_id == strategy_id)
        return db.execute(query.order_by(StrategyItem.position)).all()

    assert len(items(new)) == 2
    assert items(new) == items(old)
    version = after.version
    db.commit()

    # The old one stays in use until the copy is approved.
    assert approved_strategy(session).id == old
    decide(session, None, new, version, A.SUBMITTED, user)
    assert approved_strategy(session).id == old
    decide(session, None, new, version + 1, A.APPROVED, user)
    assert approved_strategy(session).id == new
    session.commit()
    assert status_of(db, old) is S.REPLACED


def test_only_one_open_copy_at_a_time(session, add, user):
    old = add(S.APPROVED)
    copy = open_for_editing(session, old, 1, user)
    session.commit()
    assert "already working" in refused(409, open_for_editing, session, old, 1, user)
    decide(session, None, copy.id, copy.version, A.SUBMITTED, user)
    refused(409, open_for_editing, session, old, 1, user)
    decide(session, None, copy.id, copy.version, A.REJECTED, user)
    assert open_for_editing(session, old, 1, user).id not in (old, copy.id)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (S.DRAFT, S.DRAFT),
        (S.IN_REVIEW, S.DRAFT),
        (S.REVISION_REQUESTED, S.REVISION_REQUESTED),
    ],
)
def test_editing_an_open_strategy(session, add, db, user, before, after):
    strategy_id = add(before)
    assert open_for_editing(session, strategy_id, 1, user).id == strategy_id
    session.commit()
    assert status_of(db, strategy_id) is after
    # Whoever still looks at the old text cannot approve it, even when only
    # an item was changed.
    assert db.get(Strategy, strategy_id).version == 2
    refused(409, decide, session, None, strategy_id, 1, A.SUBMITTED, user)


def test_an_edit_at_the_same_moment_is_still_a_new_version(
    session, add, db, user, monkeypatch
):
    strategy_id = add(S.DRAFT)
    made_at = db.get(Strategy, strategy_id).changed_at
    monkeypatch.setattr(models, "utc_now", lambda: made_at)
    open_for_editing(session, strategy_id, 1, user)
    session.commit()
    db.expire_all()
    assert db.get(Strategy, strategy_id).version == 2


@pytest.mark.parametrize(
    "before", [S.WAITING, S.WRITING, S.FAILED, S.REJECTED, S.REPLACED]
)
def test_closed_and_unfinished_ones_cannot_be_edited(session, add, user, before):
    refused(409, open_for_editing, session, add(before), 1, user)


# Safety


def test_other_companies_strategies_cannot_be_reached(session, add, db, user):
    theirs = add(S.IN_REVIEW, 1)
    refused(404, decide, session, None, theirs, 1, A.APPROVED, user)
    refused(404, open_for_editing, session, theirs, 1, user)
    assert approved_strategy(session) is None
    for model in (Strategy, StrategyItem, StrategyReview):
        assert session.scalars(select(model)).all() == []
        session.execute(delete(model))
    session.commit()
    assert status_of(db, theirs) is S.IN_REVIEW
    assert db.scalar(select(func.count(StrategyItem.id))) == 2


@pytest.mark.parametrize("months", [0, 2, 12])
def test_only_the_agreed_lengths(add, months):
    with pytest.raises(DatabaseError, match="ck_strategies_months"):
        add(months=months)


def test_the_ai_programs_cannot_decide():
    """What the worker runs must not use the approval rules at all."""
    programs = [APP / "worker.py", APP / "app/ai.py", APP / "app/planning.py"]
    names = ("platforms", "publisher", "social", "approved")
    programs += [APP / f"app/{name}.py" for name in names]
    programs += [*APP.glob("app/*_flow.py"), *APP.glob("app/*_tasks.py")]
    assert len(programs) == 17
    for name in programs:
        tree = ast.parse(name.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = {node.module, *(f"app.{alias.name}" for alias in node.names)}
            elif isinstance(node, ast.Import):
                names = {alias.name for alias in node.names}
            else:
                continue
            rules = {"strategies", "topics", "contents", "publishing"}
            assert not {f"app.{rule}" for rule in rules} & names, name


def test_two_approvals_at_the_same_moment(test_engine):
    """Uses real connections: both count, but only one stays approved."""
    try:
        with Session(test_engine) as db:
            company = Company(name="Race")
            user = User(email="r@x.example", full_name="R", password_hash="x")
            db.add_all([company, user])
            db.flush()
            rows = [
                Strategy(
                    company_id=company.id,
                    months=1,
                    status=S.IN_REVIEW,
                    requested_by_id=user.id,
                )
                for _ in range(4)
            ]
            db.add_all(rows)
            db.commit()
            company_id, user_id = company.id, user.id
            ids = [row.id for row in rows]
        start = threading.Barrier(len(ids))
        problems = []

        def approve(strategy_id):
            try:
                with CompanySession(test_engine) as session:
                    session.enter_company(company_id)
                    session.scalars(select(Strategy)).all()  # an old view of the data
                    start.wait(10)
                    decide(session, None, strategy_id, 1, A.APPROVED, user_id)
            except Exception as error:
                problems.append(error)

        threads = [threading.Thread(target=approve, args=(i,)) for i in ids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert problems == []
        with test_engine.connect() as connection:
            found = connection.scalars(select(Strategy.status)).all()
        assert sorted(found) == [S.APPROVED, *[S.REPLACED] * 3]
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))
