"""The rules for approving topics."""

import threading
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AuditLog,
    Base,
    Company,
    ReviewAction,
    Strategy,
    StrategyStatus,
    Topic,
    TopicKind,
    TopicPlan,
    TopicReview,
    TopicStatus,
    User,
)
from app.tenancy import CompanySession
from app.topics import approved_topics, ask_ai_to_rewrite, decide, open_for_editing

A = ReviewAction
S = TopicStatus
DECISIONS = (A.APPROVED, A.REJECTED, A.REVISION_REQUESTED)

# The approved rules, written out separately from the code on purpose.
AFTER = {
    A.APPROVED: S.APPROVED,
    A.REJECTED: S.REJECTED,
    A.REVISION_REQUESTED: S.REVISION_REQUESTED,
}
EDITABLE = {S.IN_REVIEW, S.REVISION_REQUESTED, S.APPROVED}


@pytest.fixture
def user(db):
    user = User(email="anna@example.com", full_name="Anna", password_hash="x")
    db.add(user)
    db.commit()
    return user.id


def new_strategy(company_id, user_id):
    return Strategy(
        company_id=company_id,
        months=3,
        status=StrategyStatus.APPROVED,
        requested_by_id=user_id,
    )


def new_topic(company_id, user_id, strategy_id, **values):
    values = {
        "added_by_id": user_id,
        "planned_on": date(2027, 1, 5),
        "kind": TopicKind.EVENT,
        "title": "Topic",
        "text": "Text",
        "reasoning": "Reason",
        "is_sample": True,
    } | values
    return Topic(company_id=company_id, strategy_id=strategy_id, **values)


@pytest.fixture
def strategies(db, two_companies, user):
    rows = [new_strategy(company.id, user) for company in two_companies]
    db.add_all(rows)
    db.commit()
    return [row.id for row in rows]


@pytest.fixture
def add(db, two_companies, user, strategies):
    """Returns a function that saves a topic."""

    def create(status=S.IN_REVIEW, company=0, **values):
        topic = new_topic(
            two_companies[company].id,
            user,
            strategies[company],
            status=status,
            **values,
        )
        db.add(topic)
        db.commit()
        return topic.id

    return create


@pytest.fixture
def session(new_app_session, two_companies):
    with new_app_session() as session:
        session.enter_company(two_companies[0].id)
        yield session


def topic_of(db, topic_id):
    db.expire_all()
    topic = db.get(Topic, topic_id)
    found = (topic.status, topic.version)
    db.commit()  # the sessions share one connection, so take turns
    return found


def refused(code, function, session, *args):
    with pytest.raises(HTTPException) as error:
        function(session, *args)
    session.rollback()  # as at the end of a request
    assert error.value.status_code == code
    return error.value.detail


# Decisions


@pytest.mark.parametrize("action", DECISIONS)
@pytest.mark.parametrize("before", S)
def test_every_decision_in_every_status(session, add, db, user, before, action):
    topic_id = add(before)
    args = (session, None, {topic_id: 1}, action, user, "Shorter, please")
    if before is S.IN_REVIEW:
        decide(*args)
        assert topic_of(db, topic_id) == (AFTER[action], 2)
    else:
        assert "“Topic” is" in refused(409, decide, *args)
        assert topic_of(db, topic_id) == (before, 1)
        assert db.scalar(select(func.count(TopicReview.id))) == 0
        assert db.scalar(select(func.count(AuditLog.id))) == 0


def test_the_history_and_the_audit_log(session, add, db, user):
    topic_id = add()
    decide(session, None, {topic_id: 1}, A.REVISION_REQUESTED, user, " Add prices ")
    open_for_editing(session, topic_id, 2)
    session.commit()
    decide(session, None, {topic_id: 3}, A.APPROVED, user, " ")
    rows = db.scalars(select(TopicReview).order_by(TopicReview.id)).all()
    assert [(r.topic_version, r.action, r.comment, r.user_id) for r in rows] == [
        (1, A.REVISION_REQUESTED, "Add prices", user),
        (3, A.APPROVED, None, user),
    ]
    log = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    assert [(e.action, e.details, e.user_id) for e in log] == [
        ("topic_revision_requested", {"name": "Topic"}, user),
        ("topic_approved", {"name": "Topic"}, user),
    ]


@pytest.mark.parametrize("comment", [None, "", "   "])
def test_a_request_for_changes_says_what_to_change(session, add, db, user, comment):
    topic_id = add()
    args = (session, None, {topic_id: 1}, A.REVISION_REQUESTED, user, comment)
    refused(422, decide, *args)
    assert topic_of(db, topic_id) == (S.IN_REVIEW, 1)


def test_a_decision_needs_a_person(session, add, db):
    topic_id = add()
    with pytest.raises(DatabaseError):
        decide(session, None, {topic_id: 1}, A.APPROVED, None)
    session.rollback()
    assert topic_of(db, topic_id) == (S.IN_REVIEW, 1)


def test_several_topics_at_once(session, add, db, user):
    first, second, other = add(title="A"), add(title="B"), add(title="C")
    done = decide(session, None, {second: 1, first: 1}, A.APPROVED, user)
    assert [topic.id for topic in done] == [first, second]
    assert topic_of(db, other) == (S.IN_REVIEW, 1)
    reviewed = db.scalars(select(TopicReview.topic_id).order_by(TopicReview.id)).all()
    assert reviewed == [first, second]
    names = db.scalars(select(AuditLog.details).order_by(AuditLog.id)).all()
    assert names == [{"name": "A"}, {"name": "B"}]


@pytest.mark.parametrize("problem", ["changed", "closed", "removed", "other company"])
def test_several_topics_are_all_decided_or_none(session, add, db, user, problem):
    good = add()
    bad = add(
        S.REJECTED if problem == "closed" else S.IN_REVIEW,
        company=1 if problem == "other company" else 0,
    )
    versions = {good: 1, bad: 1}
    if problem == "changed":
        db.execute(update(Topic).where(Topic.id == bad).values(version=2))
        db.commit()
    if problem == "removed":
        versions = {good: 1, bad + 99: 1}
    code = 409 if problem in ("changed", "closed") else 404
    refused(code, decide, session, None, versions, A.APPROVED, user)
    assert topic_of(db, good) == (S.IN_REVIEW, 1)
    assert db.scalar(select(func.count(TopicReview.id))) == 0


# Editing, and writing again


@pytest.mark.parametrize("before", S)
def test_editing_means_a_new_review(session, add, db, user, before):
    topic_id = add(before, error="Old problem")
    if before not in EDITABLE:
        refused(409, open_for_editing, session, topic_id, 1)
        assert topic_of(db, topic_id) == (before, 1)
        return
    topic = open_for_editing(session, topic_id, 1)
    assert topic.error is None
    session.commit()
    assert topic_of(db, topic_id) == (S.IN_REVIEW, 2)
    # Whoever still looks at the old text cannot approve it.
    refused(409, decide, session, None, {topic_id: 1}, A.APPROVED, user)
    refused(409, open_for_editing, session, topic_id, 1)


@pytest.mark.parametrize("before", S)
def test_the_ai_writes_again_only_after_a_request(session, add, db, user, before):
    topic_id = add(before)
    args = (session, None, topic_id, 1, user)
    if before is S.REVISION_REQUESTED:
        ask_ai_to_rewrite(*args)
        assert topic_of(db, topic_id) == (S.WAITING, 2)
        assert db.scalars(select(AuditLog.action)).all() == ["topic_rewrite_requested"]
    else:
        refused(409, ask_ai_to_rewrite, *args)
        assert topic_of(db, topic_id) == (before, 1)


# What the next stage may use


def test_only_approved_topics_can_be_used(session, add, monkeypatch):
    for status in S:
        add(status)
    add(S.APPROVED, company=1)
    real = add(S.APPROVED, is_sample=False, planned_on=date(2027, 1, 1))
    found = session.scalars(approved_topics()).all()
    assert [topic.status for topic in found] == [S.APPROVED, S.APPROVED]
    assert found[0].id == real  # by date
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    assert [topic.id for topic in session.scalars(approved_topics())] == [real]


# Safety


def test_other_companies_topics_cannot_be_reached(
    session, add, db, user, two_companies, strategies
):
    theirs = add(company=1)
    db.add(
        TopicPlan(
            company_id=two_companies[1].id,
            month=date(2027, 1, 1),
            per_week=3,
            strategy_id=strategies[1],
            requested_by_id=user,
        )
    )
    db.commit()
    refused(404, decide, session, None, {theirs: 1}, A.APPROVED, user)
    refused(404, open_for_editing, session, theirs, 1)
    refused(404, ask_ai_to_rewrite, session, None, theirs, 1, user)
    for model in (Topic, TopicPlan, TopicReview):
        assert session.scalars(select(model)).all() == []
        session.execute(delete(model))
    session.commit()
    assert topic_of(db, theirs) == (S.IN_REVIEW, 1)
    assert db.scalar(select(func.count(TopicPlan.id))) == 1


@pytest.mark.parametrize(
    ("values", "rule"),
    [
        ({"per_week": 4}, "per_week"),
        ({"per_week": 0}, "per_week"),
        ({"month": date(2027, 1, 2)}, "month"),
    ],
)
def test_only_agreed_plans(db, two_companies, user, strategies, values, rule):
    values = {"month": date(2027, 1, 1), "per_week": 3} | values
    db.add(
        TopicPlan(
            company_id=two_companies[0].id,
            strategy_id=strategies[0],
            requested_by_id=user,
            **values,
        )
    )
    with pytest.raises(DatabaseError, match=f"ck_topic_plans_{rule}"):
        db.commit()


def test_a_topic_comes_from_the_ai_or_from_a_person(add):
    with pytest.raises(DatabaseError, match="ck_topics_origin"):
        add(added_by_id=None)


def test_decisions_at_the_same_moment(test_engine):
    """Uses real connections: of four people with the same list, one decides."""
    try:
        with Session(test_engine) as db:
            company = Company(name="Race")
            user = User(email="r@x.example", full_name="R", password_hash="x")
            db.add_all([company, user])
            db.flush()
            strategy = new_strategy(company.id, user.id)
            db.add(strategy)
            db.flush()
            topics = [new_topic(company.id, user.id, strategy.id) for _ in range(5)]
            db.add_all(topics)
            db.commit()
            company_id, user_id = company.id, user.id
            ids = [topic.id for topic in topics]
        start = threading.Barrier(4)
        results = []

        def approve(order):
            try:
                with CompanySession(test_engine) as session:
                    session.enter_company(company_id)
                    session.scalars(select(Topic)).all()  # an old view of the data
                    start.wait(10)
                    versions = dict.fromkeys(ids[::order], 1)
                    decide(session, None, versions, A.APPROVED, user_id)
                    results.append("done")
            except HTTPException as error:
                results.append(error.status_code)
            except Exception as error:
                results.append(error)

        threads = [threading.Thread(target=approve, args=(n,)) for n in (1, -1, 1, -1)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert sorted(results, key=str) == [409, 409, 409, "done"]
        with test_engine.connect() as connection:
            assert len(connection.scalars(select(TopicReview.id)).all()) == 5
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))
