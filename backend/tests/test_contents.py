"""The rules for making content."""

import threading

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from app.approved import approved_contents
from app.config import settings
from app.contents import (
    DECISIONS,
    TEXT_FIELDS,
    ask_ai_to_write_again,
    choose_media,
    choose_platforms,
    decide,
    open_for_editing,
    remove_platform,
    submit,
)
from app.models import (
    AuditLog,
    Base,
    Company,
    Content,
    ContentMedia,
    ContentReview,
    ContentRewrite,
    ContentStatus,
    Media,
    MediaKind,
    Platform,
    ReviewAction,
    Topic,
    TopicStatus,
    User,
)
from app.tenancy import CompanySession
from app.topics import decide as decide_topics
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
A = ReviewAction
CLOSED = {S.WAITING, S.WRITING, S.REJECTED}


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
    if before in CLOSED:
        refused(409, open_for_editing, session, content_id, 1)
        assert state(db, content_id) == (before, 1)
        return
    content = open_for_editing(session, content_id, 1)
    assert content.error is None
    # Without the AI's text there is nothing left of a sample.
    assert content.is_sample is (before is not S.FAILED)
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
    if before in CLOSED:
        refused(409, ask_ai_to_write_again, *args)
        assert state(db, content_id) == (before, 1)
        return
    ask_ai_to_write_again(*args)
    assert state(db, content_id) == (S.WAITING, 2)
    saved = db.scalars(select(ContentRewrite)).all()
    assert len(saved) == (before is not S.FAILED)  # nothing to save after a failure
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


def test_the_ai_follows_the_request_for_changes(session, db, add_content, user):
    content_id = add_content(S.IN_REVIEW)
    seen = {content_id: (1, 1)}
    decide(session, None, seen, A.REVISION_REQUESTED, user, " Say more ")
    ask_ai_to_write_again(session, None, content_id, 2, None, user)
    assert state(db, content_id) == (S.WAITING, 3)
    assert db.scalar(select(ContentRewrite.comment)) == "Say more"


# Sending to review


@pytest.fixture
def add_file(db, two_companies, user, topic):
    """Returns a function that saves a file of the topic, for this content."""

    def create(content_id, kind=MediaKind.JPG):
        company_id = two_companies[0].id
        count = db.scalar(select(func.count(Media.id)))
        media = Media(
            topic_id=topic,
            name=f"a.{kind}",
            kind=kind,
            size=1,
            storage_key=f"{count:032}",
            uploaded_by_id=user,
            company_id=company_id,
        )
        db.add(media)
        db.flush()
        link = ContentMedia(content_id=content_id, media_id=media.id)
        link.company_id = company_id
        db.add(link)
        db.commit()
        return media.id

    return create


def reviews(db):
    db.expire_all()
    found = db.scalars(select(ContentReview).order_by(ContentReview.id)).all()
    return [(r.action, r.content_version, r.topic_version, r.comment) for r in found]


@pytest.mark.parametrize("before", S)
def test_only_drafts_go_to_review(session, db, add_content, user, before):
    content_id = add_content(before)
    args = (session, None, content_id, 1, user)
    if before is not S.DRAFT:
        refused(409, submit, *args)
        assert state(db, content_id) == (before, 1)
        assert reviews(db) == []
        return
    submit(*args)
    assert state(db, content_id) == (S.IN_REVIEW, 2)
    assert reviews(db) == [(A.SUBMITTED, 1, 1, None)]
    [entry] = db.scalars(select(AuditLog)).all()
    assert (entry.action, entry.user_id) == ("content_submitted", user)
    refused(409, submit, *args)  # what was on the screen is old now


def test_problems_keep_it_out_of_review(session, db, add_content, add_file, user):
    long = add_content(platform=P.X, caption="a" * 281)
    detail = refused(409, submit, session, None, long, 1, user)
    assert "The content for X (Twitter) cannot be posted" in detail
    assert "too long" in detail
    empty = add_content(caption=" ", hashtags=[])
    assert "missing" in refused(409, submit, session, None, empty, 1, user)
    picture = add_content(platform=P.INSTAGRAM)
    detail = refused(409, submit, session, None, picture, 1, user)
    assert "A picture or video is missing." in detail
    assert {state(db, i) for i in (long, empty, picture)} == {(S.DRAFT, 1)}
    add_file(picture)
    submit(session, None, picture, 1, user)
    assert state(db, picture) == (S.IN_REVIEW, 2)


def test_a_wrong_file_keeps_it_out_of_review(session, add_content, add_file, user):
    content_id = add_content(platform=P.INSTAGRAM)
    add_file(content_id, MediaKind.PNG)
    assert "a.png" in refused(409, submit, session, None, content_id, 1, user)


def test_no_review_without_an_approved_topic(session, add_content, topic, user):
    content_id = add_content()
    open_topic(session, topic, 1)
    session.commit()
    detail = refused(409, submit, session, None, content_id, 1, user)
    assert "Approve the topic first" in detail


# Deciding


@pytest.mark.parametrize("action", DECISIONS)
@pytest.mark.parametrize("before", S)
def test_deciding(session, db, add_content, user, before, action):
    content_id = add_content(before)
    args = (session, None, {content_id: (1, 1)}, action, user, " Why ")
    if before is not S.IN_REVIEW:
        refused(409, decide, *args)
        assert state(db, content_id) == (before, 1)
        assert reviews(db) == []
        return
    decide(*args)
    assert state(db, content_id) == (DECISIONS[action], 2)
    assert reviews(db) == [(action, 1, 1, "Why")]
    [entry] = db.scalars(select(AuditLog)).all()
    assert (entry.action, entry.user_id) == (f"content_{action}", user)
    assert entry.details == {"name": "Topic", "platforms": ["linkedin"]}


def test_a_request_for_changes_needs_a_comment(session, db, add_content, user):
    content_id = add_content(S.IN_REVIEW)
    args = (session, None, {content_id: (1, 1)}, A.REVISION_REQUESTED, user, "  ")
    refused(422, decide, *args)
    assert state(db, content_id) == (S.IN_REVIEW, 1)


def test_all_or_none(session, db, add_content, user):
    first = add_content(S.IN_REVIEW)
    second = add_content(S.IN_REVIEW, platform=P.X)
    draft = add_content(platform=P.FACEBOOK)
    seen = {first: (1, 1), second: (1, 1)}
    approve = (A.APPROVED, user)
    refused(409, decide, session, None, seen | {draft: (1, 1)}, *approve)
    refused(409, decide, session, None, seen | {second: (2, 1)}, *approve)
    refused(409, decide, session, None, seen | {second: (1, 2)}, *approve)
    refused(404, decide, session, None, seen | {draft + 99: (1, 1)}, *approve)
    assert state(db, first) == state(db, second) == (S.IN_REVIEW, 1)
    assert reviews(db) == []
    decide(session, None, seen, *approve)
    assert state(db, first) == state(db, second) == (S.APPROVED, 2)
    assert set(session.scalars(approved_contents())) == {
        session.get(Content, first),
        session.get(Content, second),
    }


def test_approving_checks_the_problems_again(session, db, add_content, user):
    content_id = add_content(S.IN_REVIEW, platform=P.INSTAGRAM)
    seen = {content_id: (1, 1)}
    refused(409, decide, session, None, seen, A.APPROVED, user)
    decide(session, None, seen, A.REJECTED, user)  # this is always possible
    assert state(db, content_id) == (S.REJECTED, 2)


# After the approval


def approved_ids(session):
    session.rollback()
    return [content.id for content in session.scalars(approved_contents())]


def test_editing_ends_the_approval(session, add_content, add_file, user):
    text = add_content(S.APPROVED)
    files = add_content(S.APPROVED, platform=P.X)
    media_id = add_file(files)
    assert approved_ids(session) == [text, files]
    # Choosing the same files changes nothing.
    assert choose_media(session, files, 1, {media_id}) is None
    session.commit()
    assert approved_ids(session) == [text, files]
    choose_media(session, files, 1, set())
    session.commit()
    assert approved_ids(session) == [text]
    open_for_editing(session, text, 1)
    session.commit()
    assert approved_ids(session) == []
    assert session.get(Content, files).status is S.DRAFT


def test_a_changed_topic_ends_the_approval(session, db, add_content, topic, user):
    content_id = add_content(S.IN_REVIEW)
    decide(session, None, {content_id: (1, 1)}, A.APPROVED, user)
    refused(409, submit, session, None, content_id, 2, user)  # approved already
    open_topic(session, topic, 1)
    session.commit()
    assert approved_ids(session) == []
    refused(409, submit, session, None, content_id, 2, user)
    decide_topics(session, None, {topic: 2}, A.APPROVED, user)
    assert approved_ids(session) == []  # only the topic is approved again
    submit(session, None, content_id, 2, user)
    # The version of the topic that was on the screen counts.
    refused(409, decide, session, None, {content_id: (3, 1)}, A.APPROVED, user)
    decide(session, None, {content_id: (3, 3)}, A.APPROVED, user)
    assert approved_ids(session) == [content_id]
    assert db.get(Content, content_id).topic_version == 3


def test_nothing_is_approved_while_the_topic_is_open(
    session, db, add_content, topic, user
):
    content_id = add_content(S.IN_REVIEW)
    open_topic(session, topic, 1)
    session.commit()
    args = (session, None, {content_id: (1, 2)})
    detail = refused(409, decide, *args, A.APPROVED, user)
    assert "Approve the topic first" in detail
    decide(*args, A.REVISION_REQUESTED, user, "Wait for the topic")
    assert state(db, content_id) == (S.REVISION_REQUESTED, 2)


def test_samples_do_not_count_with_the_real_ai(session, add_content, monkeypatch):
    content_id = add_content(S.APPROVED)
    assert approved_ids(session) == [content_id]
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    assert approved_ids(session) == []


@pytest.mark.parametrize("action", DECISIONS)
def test_decided_content_cannot_be_taken_away(session, db, add_content, user, action):
    content_id = add_content()
    submit(session, None, content_id, 1, user)
    decide(session, None, {content_id: (2, 1)}, action, user, "Why")
    detail = refused(409, remove_platform, session, None, content_id, 3, user)
    assert "already decided" in detail
    assert state(db, content_id) == (DECISIONS[action], 3)
    assert len(reviews(db)) == 2


def test_undecided_content_can_be_taken_away(session, db, add_content, user):
    content_id = add_content()
    submit(session, None, content_id, 1, user)
    remove_platform(session, None, content_id, 2, user)
    assert db.scalar(select(func.count(Content.id))) == 0
    assert reviews(db) == []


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
    review = ContentReview(
        content_id=content_id,
        content_version=1,
        topic_version=1,
        action=A.REJECTED,
        user_id=user,
    )
    review.company_id = two_companies[1].id
    db.add(review)
    db.commit()
    refused(404, submit, session, None, content_id, 1, user)
    for action in DECISIONS:
        refused(404, decide, session, None, {content_id: (1, 1)}, action, user, "x")
    refused(404, remove_platform, session, None, content_id, 1, user)
    assert session.scalars(approved_contents()).all() == []
    refused(404, open_for_editing, session, content_id, 1)
    refused(404, ask_ai_to_write_again, session, None, content_id, 1, "x", user)
    for model in (ContentMedia, ContentReview, ContentRewrite, Media, Content):
        assert session.scalars(select(model)).all() == []
        session.execute(delete(model))
        session.commit()
        assert db.scalar(select(func.count(model.id))) == 1
        db.commit()


def test_two_decisions_at_the_same_moment(test_engine):
    """Uses real connections. Only the first one counts."""
    try:
        with Session(test_engine) as db:
            company = Company(name="Race")
            person = User(email="d@x.example", full_name="D", password_hash="x")
            db.add_all([company, person])
            db.flush()
            strategy = new_strategy(company.id, person.id)
            db.add(strategy)
            db.flush()
            approved = TopicStatus.APPROVED
            row = new_topic(company.id, person.id, strategy.id, status=approved)
            db.add(row)
            db.flush()
            content = Content(
                company_id=company.id,
                topic_id=row.id,
                topic_version=1,
                platform=P.LINKEDIN,
                caption="Text",
                is_sample=True,
                status=S.IN_REVIEW,
                requested_by_id=person.id,
            )
            db.add(content)
            db.commit()
            company_id, user_id, content_id = company.id, person.id, content.id
        start = threading.Barrier(2)
        results = []

        def choose(action):
            try:
                with CompanySession(test_engine) as session:
                    session.enter_company(company_id)
                    session.scalars(select(Content)).all()  # an old view of the data
                    start.wait(10)
                    decide(session, None, {content_id: (1, 1)}, action, user_id)
                    results.append(DECISIONS[action])
            except Exception as error:
                results.append(error)

        threads = [
            threading.Thread(target=choose, args=(action,))
            for action in (A.APPROVED, A.REJECTED)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        [won] = [result for result in results if isinstance(result, S)]
        [lost] = [result for result in results if not isinstance(result, S)]
        assert getattr(lost, "status_code", None) == 409, results
        with test_engine.connect() as connection:
            assert connection.scalars(select(Content.status)).all() == [won]
            assert len(connection.scalars(select(ContentReview.id)).all()) == 1
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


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
