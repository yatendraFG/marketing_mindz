"""Accounts, scheduling, the publisher and the calendar."""

import threading
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

import worker
from app import publisher, publishing, social
from app.config import settings
from app.models import (
    AccountStatus,
    AuditLog,
    Base,
    Company,
    CompanyStatus,
    Content,
    ContentStatus,
    Media,
    Post,
    PostStatus,
    Role,
    SocialAccount,
    TopicStatus,
    User,
)
from app.tenancy import CompanySession
from tests.test_contents_api import (  # noqa: F401
    JPG,
    change,
    draft,
    get,
    judge,
    remove,
    rewrite,
    send,
    topic,
    upload,
    use,
)
from tests.test_topics import new_strategy, new_topic
from tests.test_topics_api import (  # noqa: F401
    MONTH,
    act,
    edit,
    editor,
    fixed_day,
    written,
)

S = PostStatus
LATER = "2027-02-10T10:00:00"  # in India, so 04:30 in UTC
LATER_UTC = datetime(2027, 2, 10, 4, 30, tzinfo=UTC)


def connect(client, platform="linkedin", name="Gamma Bakery"):
    return client.post(f"/api/accounts/{platform}/connect", json={"name": name})


def disconnect(client, platform, version):
    url = f"/api/accounts/{platform}/disconnect"
    return client.post(url, json={"version": version})


def accounts(client):
    return {a["platform"]: a for a in client.get("/api/accounts").json()}


@pytest.fixture
def approved(editor, draft):
    """Returns a function that makes approved content."""

    def create(platform="linkedin", **values):
        content = send(editor, draft(platform, **values)).json()
        return judge(editor, [content], "approved").json()[0]

    return create


@pytest.fixture
def account(editor):
    return next(a for a in connect(editor).json() if a["platform"] == "linkedin")


def schedule(client, content, at=LATER):
    body = {"version": content["version"], "at": at}
    return client.post(f"/api/contents/{content['id']}/post", json=body)


def again(client, post, at=LATER):
    body = {"version": post["version"], "at": at}
    return client.put(f"/api/posts/{post['id']}", json=body)


def cancel(client, post):
    url = f"/api/posts/{post['id']}/cancel"
    return client.post(url, json={"version": post["version"]})


def posts(client, group):
    return client.get("/api/posts", params={"group": group}).json()


@pytest.fixture
def clock(monkeypatch):
    """Returns a function that sets the time for the rules and the publisher."""

    def set_time(moment):
        for module in (publishing, publisher):
            monkeypatch.setattr(module, "utc_now", lambda: moment)

    set_time(datetime(2027, 1, 20, 12, tzinfo=UTC))
    return set_time


@pytest.fixture
def run(new_app_session, monkeypatch, db):
    """Lets the publisher work once, inside the transaction of the test."""
    monkeypatch.setattr(publisher, "CompanySession", lambda _: new_app_session())

    def once(allowed=True):
        publisher.publish_due(None, nullcontext(allowed))
        db.expire_all()

    return once


@pytest.fixture
def platform_says(monkeypatch):
    """Returns a function that replaces the platform. The list has its orders."""

    def answer(*answers):
        orders, left = [], list(answers)

        def publish(order, *, is_mock, access):
            orders.append(order)
            result = left.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(social, "publish", publish)
        return orders

    return answer


# Accounts


def test_connecting_a_mock_account(editor, db):
    assert all(not a["is_connected"] for a in accounts(editor).values())
    assert len(accounts(editor)) == 6
    assert connect(editor, name=" ").status_code == 422
    assert connect(editor, "tiktok").status_code == 422
    assert connect(editor).status_code == 200
    account = accounts(editor)["linkedin"]
    assert account["is_connected"] and account["is_mock"]
    assert account["name"] == "Gamma Bakery"
    assert connect(editor).status_code == 409
    assert disconnect(editor, "linkedin", 99).status_code == 409
    assert disconnect(editor, "x", 1).status_code == 404
    assert disconnect(editor, "linkedin", account["version"]).status_code == 200
    assert not accounts(editor)["linkedin"]["is_connected"]
    assert connect(editor, name="New name").status_code == 200
    assert accounts(editor)["linkedin"]["name"] == "New name"
    assert db.query(SocialAccount).count() == 1
    log = db.scalars(select(AuditLog.action).order_by(AuditLog.id.desc()).limit(3))
    assert list(log) == ["account_connected", "account_disconnected", "account_connected"]


def test_real_accounts_are_refused_until_they_are_built(
    editor, account, approved, monkeypatch, db, clock, run
):
    schedule(editor, approved())
    monkeypatch.setattr(settings, "social_mode_default", "real")
    response = connect(editor, "x")
    assert response.status_code == 409
    assert "not connected yet" in response.json()["detail"]
    clock(LATER_UTC)
    run()
    assert db.scalar(select(Post.status)) is S.FAILED


# Scheduling


def test_scheduling(editor, account, approved, db, clock):
    content = approved()
    response = schedule(editor, content)
    assert response.status_code == 201
    post = response.json()
    assert (post["status"], post["is_mock"]) == ("scheduled", True)
    assert post["local_time"] == LATER
    assert post["text"] is None and post["account_name"] == "Gamma Bakery"
    saved = db.scalars(select(Post)).one()
    assert saved.scheduled_at == LATER_UTC
    assert get(editor, content)["post"] == post
    assert posts(editor, "upcoming") == [post]
    assert posts(editor, "history") == posts(editor, "attention") == []
    entry = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).one()
    assert entry.action == "post_scheduled"
    assert entry.details == {"name": "Topic 2", "platforms": ["linkedin"]}


def test_only_approved_content_can_be_scheduled(editor, account, draft, topic, clock):
    content = draft()
    refused = "Only approved content"
    assert refused in schedule(editor, content).json()["detail"]
    content = send(editor, content).json()
    assert schedule(editor, content).status_code == 409
    [content] = judge(editor, [content], "approved").json()
    assert schedule(editor, content | {"version": 1}).status_code == 409
    assert editor.post("/api/contents/9999/post", json={"version": 1}).status_code == 404
    edit(editor, topic, text="Other")
    assert refused in schedule(editor, content).json()["detail"]


def test_an_account_is_needed(editor, approved, clock):
    content = approved()
    response = schedule(editor, content)
    assert response.status_code == 409
    assert "Connect an account for LinkedIn" in response.json()["detail"]
    connect(editor, "x")
    assert schedule(editor, content).status_code == 409


@pytest.mark.parametrize(
    "at", ["2027-01-20T17:29", "2026-02-01T10:00", "2029-01-01T10:00", "soon"]
)
def test_times_that_are_refused(editor, account, approved, clock, at):
    assert schedule(editor, approved(), at).status_code == 422


def test_a_time_zone_from_the_request_is_refused(editor, account, approved, clock):
    assert schedule(editor, approved(), LATER + "+00:00").status_code == 422


def test_a_time_that_the_clock_skips(editor, account, approved, clock, db, two_companies):
    content = approved()
    company = Company.id == two_companies[0].id
    db.execute(update(Company).where(company).values(time_zone="Europe/Berlin"))
    db.commit()
    response = schedule(editor, content, "2027-03-28T02:30")
    assert response.status_code == 422
    assert "does not exist" in response.json()["detail"]
    assert schedule(editor, content, "2027-03-28T03:30").status_code == 201
    assert db.scalar(select(Post.scheduled_at)) == datetime(
        2027, 3, 28, 1, 30, tzinfo=UTC
    )


def test_only_one_post_for_each_content(editor, account, approved, clock, db):
    content = approved()
    post = schedule(editor, content).json()
    response = schedule(editor, content)
    assert response.status_code == 409
    assert "scheduled already" in response.json()["detail"]
    moved = again(editor, post, "2027-02-11T10:00").json()
    assert moved["local_time"] == "2027-02-11T10:00:00"
    assert again(editor, post).status_code == 409  # the old version
    assert cancel(editor, post).status_code == 409
    cancelled = cancel(editor, moved).json()
    assert cancelled["status"] == "cancelled"
    assert cancel(editor, cancelled).status_code == 409
    assert again(editor, cancelled).status_code == 409
    assert get(editor, content)["post"] is None
    # Now there is room for another one.
    assert schedule(editor, content).status_code == 201
    assert len(posts(editor, "history")) == 1


def test_planned_content_cannot_change(editor, account, approved, topic, clock):
    content = approved()
    file = upload(editor, topic).json()
    post = schedule(editor, content).json()
    answers = [
        change(editor, content, caption="New"),
        use(editor, content, file),
        rewrite(editor, content, "Shorter"),
    ]
    for answer in answers:
        assert answer.status_code == 409
        assert "Cancel that first" in answer.json()["detail"]
    cancel(editor, post)
    assert change(editor, content, caption="New").json()["status"] == "draft"


# Publishing


def test_the_publisher_waits_for_the_right_time(
    editor, account, approved, topic, clock, run, db
):
    content = approved(caption="Fresh bread", hashtags=["bread"])
    schedule(editor, content)
    clock(LATER_UTC - timedelta(seconds=1))
    run()
    assert db.scalar(select(Post.status)) is S.SCHEDULED
    clock(LATER_UTC)
    run(allowed=False)  # another program is publishing already
    assert db.scalar(select(Post.status)) is S.SCHEDULED
    run()
    [post] = posts(editor, "history")
    assert (post["status"], post["is_mock"], post["url"]) == ("published", True, None)
    assert post["text"] == "Fresh bread\n\n#bread"
    assert post["published_local"] == LATER
    assert post["title"] is None and post["error"] is None
    entry = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).one()
    assert (entry.action, entry.user_id) == ("post_published", None)

    # Published content is closed, and is never posted again.
    run()
    assert len(posts(editor, "history")) == 1
    assert schedule(editor, content, None).status_code == 409
    assert again(editor, post, None).status_code == 409
    assert cancel(editor, post).status_code == 409
    response = change(editor, content, caption="New")
    assert "published, and therefore closed" in response.json()["detail"]
    edit(editor, topic, text="Other")
    act(editor, [editor.get(f"/api/topics/{topic['id']}").json()], "approved")
    assert send(editor, content).status_code == 409


def test_publishing_now(editor, account, approved, clock, run):
    assert schedule(editor, approved(), None).status_code == 201
    run()
    assert posts(editor, "history")[0]["status"] == "published"


def test_what_the_platform_gets(
    editor, approved, draft, topic, clock, run, platform_says, db
):
    connect(editor, "pinterest")
    content = draft("pinterest", title="Bread", description="Fresh")
    file = upload(editor, topic).json()
    content = send(editor, use(editor, content, file).json()).json()
    [content] = judge(editor, [content], "approved").json()
    orders = platform_says(social.Posted("https://pin.example/1"))
    schedule(editor, content, None)
    run()
    [order] = orders
    assert (order.platform, order.title, order.text) == ("pinterest", "Bread", "Fresh")
    assert [path.read_bytes() for path in order.files] == [JPG]
    [post] = posts(editor, "history")
    assert (post["url"], post["files"]) == ("https://pin.example/1", ["bread.jpg"])


@pytest.mark.parametrize(("minutes", "status"), [(10, "published"), (11, "missed")])
def test_a_late_post_is_never_sent(
    editor, account, approved, clock, run, minutes, status
):
    content = approved()
    schedule(editor, content)
    clock(LATER_UTC + timedelta(minutes=minutes))
    run()
    post = get(editor, content)["post"]
    assert post["status"] == status
    if status == "missed":
        assert posts(editor, "attention") == [post]
        run()
        assert get(editor, content)["post"] == post
        # A person decides: another time, now, or not at all.
        assert again(editor, post, None).json()["status"] == "scheduled"
        run()
        assert get(editor, content)["post"]["status"] == "published"


def test_it_tries_again_when_nothing_was_posted(
    editor, account, approved, clock, run, platform_says
):
    busy = social.NotPosted("The platform is busy.", temporary=True)
    orders = platform_says(busy, busy, social.Posted(None))
    content = approved()
    schedule(editor, content)
    now = LATER_UTC
    for tries, wait in ((1, 60), (2, 120)):
        clock(now)
        run()
        run()  # not at once
        post = get(editor, content)["post"]
        assert (post["status"], len(orders)) == ("scheduled", tries)
        assert post["error"] == "The platform is busy."
        now += timedelta(seconds=wait)
    clock(now)
    run()
    post = get(editor, content)["post"]
    assert (post["status"], post["error"], len(orders)) == ("published", None, 3)


def test_after_three_tries_a_person_decides(
    editor, account, approved, clock, run, platform_says
):
    busy = social.NotPosted("The platform is busy.", temporary=True)
    orders = platform_says(busy, busy, busy, social.Posted(None))
    content = approved()
    schedule(editor, content)
    for minutes in (0, 1, 3, 6):
        clock(LATER_UTC + timedelta(minutes=minutes))
        run()
    post = get(editor, content)["post"]
    assert (post["status"], len(orders)) == ("failed", 3)
    assert not post["is_uncertain"]
    again(editor, post, None)
    run()
    assert get(editor, content)["post"]["status"] == "published"


def test_when_nobody_knows_it_is_not_tried_again(
    editor, account, approved, clock, run, platform_says
):
    orders = platform_says(TimeoutError("secret detail"))
    content = approved()
    schedule(editor, content)
    clock(LATER_UTC)
    run()
    run()
    post = get(editor, content)["post"]
    assert (post["status"], post["is_uncertain"], len(orders)) == ("failed", True, 1)
    assert "not known whether" in post["error"]
    assert "secret" not in post["error"]


def test_a_crash_while_posting(editor, account, approved, clock, run, db, platform_says):
    orders = platform_says()
    content = approved()
    schedule(editor, content)
    db.execute(update(Post).values(status=S.PUBLISHING))
    db.commit()
    post = get(editor, content)["post"]
    assert cancel(editor, post).status_code == 409
    assert again(editor, post).status_code == 409
    run()
    post = get(editor, content)["post"]
    assert (post["status"], post["is_uncertain"], orders) == ("failed", True, [])


def test_everything_is_checked_once_more(
    editor, account, approved, topic, clock, run, platform_says, db
):
    orders = platform_says()
    content = approved()

    def result():
        schedule(editor, content, None)
        run()
        post = get(editor, content)["post"]
        assert post["status"] == "failed"
        cancel(editor, post)
        return post["error"]

    # The account was disconnected.
    post = schedule(editor, content).json()
    now = accounts(editor)["linkedin"]
    assert now["scheduled_posts"] == 1
    disconnect(editor, "linkedin", now["version"])
    clock(LATER_UTC)
    run()
    post = get(editor, content)["post"]
    assert "not connected any more" in post["error"]
    assert again(editor, post, None).status_code == 409
    connect(editor)
    cancel(editor, post)

    # The text is too long, whatever else went wrong before.
    db.execute(update(Content).values(caption="a" * 3001))
    db.commit()
    assert "too long" in result()
    db.execute(update(Content).values(caption="Text"))
    db.commit()

    # A sample never goes to a real account.
    db.execute(update(SocialAccount).values(is_mock=False))
    db.commit()
    assert "only a sample" in result()
    db.execute(update(SocialAccount).values(is_mock=True))
    db.commit()

    # The topic was changed after scheduling.
    post = schedule(editor, content, None).json()
    edit(editor, topic, text="Other")
    run()
    post = get(editor, content)["post"]
    assert "approval does not count" in post["error"]
    assert orders == []


def test_a_missing_file(editor, draft, topic, clock, run, storage_dir, platform_says):
    orders = platform_says()
    connect(editor, "instagram")
    content = use(editor, draft("instagram"), upload(editor, topic).json()).json()
    [content] = judge(editor, [send(editor, content).json()], "approved").json()
    schedule(editor, content, None)
    for path in storage_dir.rglob("*"):
        if path.is_file():
            path.unlink()
    run()
    post = get(editor, content)["post"]
    assert "missing on the server PC" in post["error"]
    assert not post["is_uncertain"] and orders == []


def test_a_suspended_company_posts_nothing(
    editor, account, approved, clock, run, db, two_companies
):
    schedule(editor, approved())
    mine = Company.id == two_companies[0].id
    db.execute(update(Company).where(mine).values(status=CompanyStatus.SUSPENDED))
    db.commit()
    clock(LATER_UTC)
    run()
    assert db.scalar(select(Post.status)) is S.SCHEDULED
    db.execute(update(Company).where(mine).values(status=CompanyStatus.ACTIVE))
    db.commit()
    clock(LATER_UTC + timedelta(hours=1))
    run()
    assert db.scalar(select(Post.status)) is S.MISSED


# Calendar


def by_hand(client, post, version=None):
    url = f"/api/posts/{post['id']}/by-hand"
    if version is None:
        return client.get(url)
    return client.post(url, json={"version": version})


@pytest.fixture
def own_words(db):
    """Nothing that the test writes is a sample."""

    def mark(content):
        db.execute(update(Content).where(Content.id == content["id"]).values(is_sample=False))
        db.commit()
        return content

    return mark


def test_posting_by_hand(editor, account, approved, own_words, clock, run, db):
    post = schedule(editor, own_words(approved())).json()
    shown = by_hand(editor, post).json()
    assert shown["text"] and shown["version"] == post["version"]
    assert posts(editor, "upcoming")  # looking at it changes nothing
    assert by_hand(editor, post, post["version"] + 1).status_code == 409
    done = by_hand(editor, post, post["version"]).json()
    assert (done["status"], done["is_by_hand"], done["is_mock"]) == ("published", True, False)
    assert done["text"] == shown["text"]
    clock(LATER_UTC)
    run()  # it does not go out again
    assert [p["version"] for p in posts(editor, "history")] == [done["version"]]
    assert by_hand(editor, post, done["version"]).status_code == 409
    action = db.scalar(select(AuditLog.action).order_by(AuditLog.id.desc()).limit(1))
    assert action == "post_by_hand"


def test_it_was_not_posted_by_hand_after_all(
    editor, account, approved, own_words, clock, run
):
    post = schedule(editor, own_words(approved())).json()
    url = f"/api/posts/{post['id']}/not-by-hand"
    assert editor.post(url, json={"version": post["version"]}).status_code == 409
    done = by_hand(editor, post, post["version"]).json()
    back = editor.post(url, json={"version": done["version"]}).json()
    assert (back["status"], back["is_by_hand"], back["is_mock"]) == ("failed", False, True)
    assert back["published_local"] is None and "not posted yet" in back["error"]
    again(editor, back, None)
    run()
    [post] = posts(editor, "history")
    assert editor.post(url, json={"version": post["version"]}).status_code == 409


def test_a_mock_can_still_be_posted_by_hand(editor, account, approved, own_words, clock, run):
    schedule(editor, own_words(approved()), None)
    run()
    [post] = posts(editor, "history")
    assert post["is_mock"] and by_hand(editor, post, post["version"]).status_code == 200


@pytest.mark.parametrize(
    "status, answer",
    [(S.SCHEDULED, 409), (S.PUBLISHING, 409), (S.PUBLISHED, 409), (S.FAILED, 200), (S.MISSED, 200)],
)
def test_a_real_post_is_never_there_twice(
    editor, account, approved, own_words, clock, db, status, answer
):
    post = schedule(editor, own_words(approved())).json()
    db.execute(update(Post).values(is_mock=False, status=status))
    db.commit()
    assert by_hand(editor, post).status_code == answer


def test_a_sample_is_not_posted_by_hand(editor, account, approved, clock, db):
    content = approved()
    db.execute(update(Content).values(is_sample=True))
    db.commit()
    assert by_hand(editor, schedule(editor, content).json()).status_code == 409


def test_the_calendar(editor, approved, draft, written, topic, clock, run):
    empty = written(TopicStatus.APPROVED, day=5)
    written(TopicStatus.REJECTED, day=6)
    connect(editor)
    connect(editor, "facebook")
    content, second = approved(), approved("facebook")
    send(editor, draft("x"))
    draft("youtube")

    def seen(**period):
        items = editor.get("/api/calendar", params=MONTH | period).json()
        return [(i["day"][-2:], i["time"], i["platform"], i["state"]) for i in items]

    assert seen() == [
        ("02", None, "linkedin", "approved"),
        ("02", None, "facebook", "approved"),
        ("02", None, "x", "in_review"),
        ("02", None, "youtube", "planned"),
        ("05", None, None, "planned"),
        ("06", None, None, "rejected"),
    ]
    assert empty["title"] == "Topic 5"
    post = schedule(editor, content, "2027-02-28T23:30").json()  # still February
    assert seen()[-1] == ("28", "23:30:00", "linkedin", "scheduled")
    assert len(seen()) == 6
    again(editor, post, "2027-03-01T00:00")
    assert len(seen()) == 5
    march = {"start": "2027-03-01", "end": "2027-03-31"}
    assert seen(**march) == [("01", "00:00:00", "linkedin", "scheduled")]
    schedule(editor, second)
    clock(LATER_UTC)
    run()
    assert ("10", "10:00:00", "facebook", "published") in seen()
    clock(LATER_UTC + timedelta(days=60))
    run()
    assert seen(**march) == [("01", "00:00:00", "linkedin", "attention")]
    assert editor.get("/api/calendar", params={"start": "2027-01-01"}).status_code == 422


# Who may do what


@pytest.mark.parametrize("role", [*Role, None])
def test_roles(sign_in, two_companies, editor, approved, account, clock, role):
    """All five roles. None is the Super Admin."""
    post = schedule(editor, approved()).json()
    client = sign_in(role, two_companies[0])
    views = [
        client.get("/api/accounts"),
        client.get("/api/calendar", params=MONTH),
        client.get("/api/posts", params={"group": "upcoming"}),
    ]
    assert {v.status_code for v in views} == {403 if role is None else 200}
    may_connect = role in (Role.COMPANY_ADMIN, Role.SOCIAL_MEDIA_MANAGER)
    may_publish = may_connect or role is Role.MARKETING_MANAGER
    answers = [connect(client, "facebook"), disconnect(client, "linkedin", 1)]
    assert [a.status_code for a in answers] == ([200] * 2 if may_connect else [403] * 2)
    if may_connect:
        connect(editor)
    moved = again(client, post)
    assert moved.status_code == (200 if may_publish else 403)
    done = cancel(client, moved.json() if may_publish else post)
    assert done.status_code == (200 if may_publish else 403)
    other = schedule(client, {"id": post["content_id"], "version": 0})
    assert other.status_code == (409 if may_publish else 403)


def test_another_company_reaches_nothing(
    sign_in, two_companies, editor, approved, account, clock
):
    content = approved()
    post = schedule(editor, content).json()
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    connect(other)
    assert other.get("/api/calendar", params=MONTH).json() == []
    assert posts(other, "upcoming") == []
    answers = [schedule(other, content), again(other, post), cancel(other, post)]
    assert {answer.status_code for answer in answers} == {404}
    assert disconnect(other, "linkedin", accounts(other)["linkedin"]["version"])
    assert accounts(editor)["linkedin"]["is_connected"]
    assert posts(editor, "upcoming") == [post]


# At the same moment, with real connections


@pytest.fixture
def real_content(test_engine):
    """Approved content of a real company, with an account."""
    with Session(test_engine) as db:
        company = Company(name="Race")
        user = User(email="p@x.example", full_name="P", password_hash="x")
        db.add_all([company, user])
        db.flush()
        strategy = new_strategy(company.id, user.id)
        db.add(strategy)
        db.flush()
        approved = TopicStatus.APPROVED
        topic = new_topic(company.id, user.id, strategy.id, status=approved)
        account = SocialAccount(
            company_id=company.id,
            platform="linkedin",
            name="Race",
            is_mock=True,
            status=AccountStatus.CONNECTED,
            connected_by_id=user.id,
            connected_at=datetime.now(UTC),
        )
        db.add_all([topic, account])
        db.flush()
        content = Content(
            company_id=company.id,
            topic_id=topic.id,
            topic_version=1,
            platform="linkedin",
            caption="Text",
            is_sample=True,
            status=ContentStatus.APPROVED,
            requested_by_id=user.id,
        )
        db.add(content)
        db.commit()
        ids = company.id, content.id, user.id
    yield ids
    with test_engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(delete(table))


def together(*actions):
    """Runs them at the same moment, and returns their answers."""
    start, results = threading.Barrier(len(actions)), []

    def one(action):
        try:
            start.wait(10)
            results.append(action())
        except Exception as error:
            results.append(error)

    threads = [threading.Thread(target=one, args=(action,)) for action in actions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return results


def test_several_people_publish_at_once(test_engine, real_content, monkeypatch):
    company_id, content_id, user_id = real_content

    def ask():
        with CompanySession(test_engine) as session:
            session.enter_company(company_id)
            publishing.schedule(session, None, content_id, 1, None, user_id)
            return "ok"

    results = together(ask, ask, ask, ask)
    assert results.count("ok") == 1, results
    assert [r.status_code for r in results if r != "ok"] == [409] * 3
    orders = []

    def publish(order, *, is_mock, access):
        orders.append(order)
        return social.Posted(None)

    monkeypatch.setattr(social, "publish", publish)
    # Two workers by mistake. Even without their lock it is posted only once.
    with Session(test_engine) as db:
        post_id = db.scalar(select(Post.id))
    results = together(
        *[lambda: publisher.publish(test_engine, post_id, company_id)] * 3
    )
    assert results == [None] * 3
    assert len(orders) == 1


def test_only_one_worker_publishes(test_engine, real_content, monkeypatch):
    company_id, content_id, user_id = real_content
    monkeypatch.setattr(worker, "engine", test_engine)
    with CompanySession(test_engine) as session:
        session.enter_company(company_id)
        publishing.schedule(session, None, content_id, 1, None, user_id)

    def state():
        with Session(test_engine) as db:
            return db.scalar(select(Post.status))

    with worker.only_worker("publisher") as mine:
        assert mine
        worker.publish_waiting_posts()
        assert state() is S.SCHEDULED
    # Other work of the worker does not stop it.
    with worker.only_worker():
        worker.publish_waiting_posts()
    assert state() is S.PUBLISHED


def test_a_mysql_problem_does_not_stop_the_worker(monkeypatch, caplog):
    broken = create_engine("mysql+pymysql://nobody:x@127.0.0.1:1/none")
    monkeypatch.setattr(worker, "engine", broken)
    worker.publish_waiting_posts()
    assert "MySQL problem" in caplog.text
