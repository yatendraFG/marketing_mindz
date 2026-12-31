"""The rules for making content."""

import threading

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from app.config import settings
from app.contents import (
    TEXT_FIELDS,
    ask_ai_to_write_again,
    choose_platforms,
    open_for_editing,
)
from app.models import (
    AuditLog,
    Base,
    Company,
    Content,
    ContentMedia,
    ContentRewrite,
    ContentStatus,
    Media,
    MediaKind,
    Platform,
    Topic,
    TopicStatus,
    User,
)
from app.tenancy import CompanySession
from app.topics import open_for_editing as open_topic

# Fixtures: companies, strategies, topics and a session of the first company.
from tests.test_topics import (  # noqa: F401
    add,
    new_strategy,
    new_topic,
    refused,
    session,
    strategies,
    user,
)

P = Platform
S = ContentStatus
OPEN = {S.DRAFT, S.FAILED}


@pytest.fixture
def topic(add):
    return add(TopicStatus.APPROVED)


@pytest.fixture
def add_content(db, two_companies, user, topic):
    """Returns a function that saves content."""

    def create(status=S.DRAFT, company=0, **values):
        values = {
            "topic_id": topic,
            "topic_version": 1,
            "platform": P.LINKEDIN,
            "caption": "Old text",
            "hashtags": ["bread"],
            "is_sample": True,
        } | values
        content = Content(
            company_id=two_companies[company].id,
            status=status,
            requested_by_id=user,
            **values,
        )
        db.add(content)
        db.commit()
        return content.id

    return create


def state(db, content_id):
    db.expire_all()
    content = db.get(Content, content_id)
    found = (content.status, content.version)
    db.commit()
    return found


# Choosing platforms


def test_each_platform_gets_its_own_content(session, db, user, topic):
    made = choose_platforms(session, None, topic, 1, {P.X, P.LINKEDIN}, user)
    assert [c.platform for c in made] == [P.LINKEDIN, P.X]
    assert all((c.status, c.topic_version) == (S.WAITING, 1) for c in made)
    # Asking again only adds what is new.
    made = choose_platforms(session, None, topic, 1, {P.X, P.YOUTUBE}, user)
    assert [c.platform for c in made] == [P.YOUTUBE]
    assert choose_platforms(session, None, topic, 1, {P.X}, user) == []
    assert db.scalar(select(func.count(Content.id))) == 3
    log = db.execute(select(AuditLog.action, AuditLog.details, AuditLog.user_id)).all()
    assert log == [
        ("content_requested", {"name": "Topic", "platforms": ["linkedin", "x"]}, user),
        ("content_requested", {"name": "Topic", "platforms": ["youtube"]}, user),
    ]


@pytest.mark.parametrize("status", set(TopicStatus) - {TopicStatus.APPROVED})
def test_only_for_approved_topics(session, db, add, user, status):
    topic_id = add(status)
    detail = refused(409, choose_platforms, session, None, topic_id, 1, {P.X}, user)
    assert "Approve the topic first" in detail
    assert db.scalar(select(func.count(Content.id))) == 0


def test_only_for_the_topic_on_the_screen(session, db, user, topic):
    refused(409, choose_platforms, session, None, topic, 2, {P.X}, user)
    refused(404, choose_platforms, session, None, topic + 99, 1, {P.X}, user)


def test_no_content_from_samples_with_the_real_ai(session, user, topic, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    refused(409, choose_platforms, session, None, topic, 1, {P.X}, user)


def test_a_platform_only_once_for_each_topic(add_content):
    add_content()
    with pytest.raises(DatabaseError, match="Duplicate"):
        add_content()


# Editing


@pytest.mark.parametrize("before", S)
def test_editing(session, db, add_content, before):
    content_id = add_content(before, error="Old problem")
    if before not in OPEN:
        refused(409, open_for_editing, session, content_id, 1)
        assert state(db, content_id) == (before, 1)
        return
    content = open_for_editing(session, content_id, 1)
    assert content.error is None
    # Without the AI's text there is nothing left of a sample.
    assert content.is_sample is (before is S.DRAFT)
    session.commit()
    assert state(db, content_id) == (S.DRAFT, 2)
    refused(409, open_for_editing, session, content_id, 1)


def test_content_stays_when_the_topic_changes(session, db, add_content, topic, user):
    content_id = add_content()
    open_topic(session, topic, 1)
    session.commit()
    content = session.get(Content, content_id)
    assert content.topic_version != session.get(Topic, topic).version
    # People can go on with it, but the AI waits for the new approval.
    open_for_editing(session, content_id, 1)
    session.commit()
    args = (session, None, content_id, 2, "Shorter", user)
    assert "Approve the topic" in refused(409, ask_ai_to_write_again, *args)


# Writing again


@pytest.mark.parametrize("before", S)
def test_writing_again(session, db, add_content, user, before):
    content_id = add_content(before)
    args = (session, None, content_id, 1, " Shorter ", user)
    if before not in OPEN:
        refused(409, ask_ai_to_write_again, *args)
        assert state(db, content_id) == (before, 1)
        return
    ask_ai_to_write_again(*args)
    assert state(db, content_id) == (S.WAITING, 2)
    saved = db.scalars(select(ContentRewrite)).all()
    assert len(saved) == (before is S.DRAFT)  # nothing to save after a failure
    if saved:
        assert (saved[0].comment, saved[0].content_version) == ("Shorter", 1)
        assert (saved[0].caption, saved[0].hashtags) == ("Old text", ["bread"])
        assert (saved[0].user_id, saved[0].is_sample) == (user, True)
    assert db.get(Content, content_id).caption == "Old text"
    [entry] = db.scalars(select(AuditLog)).all()
    assert entry.action == "content_rewrite_requested"
    assert entry.details == {"name": "Topic", "platforms": ["linkedin"]}


@pytest.mark.parametrize("comment", [None, "", "  "])
def test_a_comment_is_needed_except_after_a_failure(
    session, db, add_content, user, comment
):
    content_id = add_content()
    args = (session, None, content_id, 1, comment, user)
    refused(422, ask_ai_to_write_again, *args)
    assert state(db, content_id) == (S.DRAFT, 1)
    failed = add_content(S.FAILED, platform=P.X, caption=None, is_sample=None)
    ask_ai_to_write_again(session, None, failed, 1, comment, user)
    assert state(db, failed) == (S.WAITING, 2)


def test_every_part_of_the_text_is_saved():
    parts = "caption title description hashtags call_to_action image_prompt"
    assert set(TEXT_FIELDS) == {*parts.split(), "video_prompt"}


# Safety


def test_other_companies_content_cannot_be_reached(
    session, db, add, add_content, two_companies, user
):
    theirs = add(TopicStatus.APPROVED, company=1)
    content_id = add_content(company=1, topic_id=theirs)
    media = Media(
        topic_id=theirs,
        name="a.jpg",
        kind=MediaKind.JPG,
        size=1,
        storage_key="a" * 32,
        uploaded_by_id=user,
    )
    rewrite = ContentRewrite(
        content_id=content_id,
        content_version=1,
        comment="x",
        is_sample=True,
        user_id=user,
    )
    media.company_id = rewrite.company_id = two_companies[1].id
    db.add_all([media, rewrite])
    db.flush()
    link = ContentMedia(content_id=content_id, media_id=media.id)
    link.company_id = two_companies[1].id
    db.add(link)
    db.commit()
    refused(404, choose_platforms, session, None, theirs, 1, {P.X}, user)
    refused(404, open_for_editing, session, content_id, 1)
    refused(404, ask_ai_to_write_again, session, None, content_id, 1, "x", user)
    for model in (ContentMedia, ContentRewrite, Media, Content):
        assert session.scalars(select(model)).all() == []
        session.execute(delete(model))
        session.commit()
        assert db.scalar(select(func.count(model.id))) == 1
        db.commit()


def test_at_the_same_moment(test_engine):
    """Uses real connections: several people choose platforms, or edit the topic."""
    try:
        with Session(test_engine) as db:
            company = Company(name="Race")
            person = User(email="c@x.example", full_name="C", password_hash="x")
            db.add_all([company, person])
            db.flush()
            strategy = new_strategy(company.id, person.id)
            db.add(strategy)
            db.flush()
            approved = TopicStatus.APPROVED
            row = new_topic(company.id, person.id, strategy.id, status=approved)
            db.add(row)
            db.commit()
            company_id, user_id, topic_id = company.id, person.id, row.id
        start = threading.Barrier(4)
        results = []

        def choose(platforms):
            try:
                with CompanySession(test_engine) as session:
                    session.enter_company(company_id)
                    session.scalars(select(Content)).all()  # an old view of the data
                    start.wait(10)
                    made = choose_platforms(
                        session, None, topic_id, 1, platforms, user_id
                    )
                    results.append(len(made))
            except Exception as error:
                results.append(error)

        wanted = [{P.X, P.LINKEDIN}, {P.X, P.LINKEDIN}, set(P), set(P)]
        threads = [threading.Thread(target=choose, args=(w,)) for w in wanted]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert sum(results) == len(P), results
        with test_engine.connect() as connection:
            assert len(connection.scalars(select(Content.id)).all()) == len(P)
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))
