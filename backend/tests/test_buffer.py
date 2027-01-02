"""Real accounts through Buffer. Its answers are made up here: nothing is sent."""

import base64
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app import buffer, post_numbers, social
from app.config import settings
from app.models import Metric, Platform, Post, PostMetric, PostStatus
from tests.test_publishing import (  # noqa: F401
    JPG,
    account,
    accounts,
    again,
    approved,
    clock,
    connect,
    disconnect,
    draft,
    editor,
    fixed_day,
    judge,
    posts,
    run,
    schedule,
    send,
    topic,
    upload,
    use,
    written,
)

S = PostStatus
NOW = datetime(2027, 1, 20, 12, tzinfo=UTC)
PAGE = {
    "id": "page-1",
    "name": "bakery",
    "displayName": "Gamma Bakery",
    "service": "facebook",
    "type": "page",
    "isDisconnected": False,
    "isLocked": False,
    "organizationId": "org-1",
}
INSTAGRAM = PAGE | {"id": "ig-1", "service": "instagram", "type": "business"}
SENT = {"status": "sent", "externalLink": "https://facebook.com/1", "error": None}


class FakeBuffer:
    """Keeps what it was asked. An answer can also be an exception."""

    def __init__(self):
        self.channels = [dict(PAGE), dict(INSTAGRAM)]
        self.created = {"__typename": "PostActionSuccess", "post": {"id": "post-1"}}
        self.state = dict(SENT)
        self.numbers = {}
        self.upload = (201, {"id": "asset-1", "status": "ready"})
        self.assets = []
        self.posts, self.uploads = [], []

    def post(self, url, *, headers, timeout, json=None, content=None):
        assert headers["Authorization"] == "Bearer test-key"
        if url == buffer.UPLOAD_URL:
            self.uploads.append((headers, content))
            return httpx.Response(self.upload[0], json=self.upload[1])
        assert url == buffer.URL
        query, variables = json["query"], json["variables"]
        if "createPost" in query:
            self.posts.append(variables["input"])
            answer = self.created
            if isinstance(answer, Exception):
                raise answer
            if isinstance(answer, httpx.Response):
                return answer
            data = {"createPost": answer}
        elif "organizations" in query:
            data = {"account": {"organizations": [{"id": "org-1"}]}}
        elif "channels(" in query:
            data = {"channels": self.channels}
        elif "assets(" in query:
            status = self.assets.pop(0)
            data = {"assets": {"edges": [{"node": {"id": "a", "status": status}}]}}
        elif "metricsUpdatedAt" in query:
            data = {
                f"p{name[1:]}": self.numbers.get(value["id"])
                for name, value in variables.items()
            }
        else:
            data = {"post": self.state}
        return httpx.Response(200, json={"data": data})


@pytest.fixture
def real(monkeypatch, two_companies):
    fake = FakeBuffer()
    monkeypatch.setattr(httpx, "post", fake.post)
    monkeypatch.setattr(settings, "social_mode_default", "buffer")
    monkeypatch.setattr(settings, "buffer_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "buffer_company_id", two_companies[0].id)
    monkeypatch.setattr(buffer.time, "sleep", lambda _: None)
    return fake


def choose(client, platform="facebook", channel_id="page-1"):
    url = f"/api/accounts/{platform}/connect"
    return client.post(url, json={"channel_id": channel_id})


def channels(client, platform="facebook"):
    return client.get(f"/api/accounts/{platform}/channels")


# Connecting


def test_connecting_a_real_account(real, editor):
    found = channels(editor)
    assert found.json() == [
        {"id": "page-1", "name": "Gamma Bakery", "kind": "Page", "problem": None}
    ]
    assert choose(editor, channel_id="ig-1").status_code == 422  # not for Facebook
    assert choose(editor, channel_id=None).status_code == 422
    assert connect(editor, "facebook").status_code == 422  # a name is not enough
    assert choose(editor).status_code == 200
    page = accounts(editor)["facebook"]
    assert page["is_connected"] and page["can_be_real"] and not page["is_mock"]
    assert page["name"] == "Gamma Bakery"
    # The others stay mocks.
    assert channels(editor, "linkedin").json() == []
    connect(editor, "linkedin")
    linkedin = accounts(editor)["linkedin"]
    assert linkedin["is_mock"] and not linkedin["can_be_real"]


def test_nothing_is_connected_at_buffer_yet(real, editor):
    real.channels = []
    answer = channels(editor)
    assert (answer.status_code, answer.json()) == (200, [])


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"isDisconnected": True}, "lost the connection"),
        ({"isLocked": True}, "locked"),
        ({"type": "group"}, "groups"),
    ],
)
def test_accounts_that_cannot_be_used(real, editor, changes, reason):
    real.channels = [PAGE | changes]
    assert reason in channels(editor).json()[0]["problem"]
    assert choose(editor).status_code == 409


def test_a_personal_instagram_account(real, editor):
    real.channels = [INSTAGRAM | {"type": "profile"}]
    assert "personal account" in channels(editor, "instagram").json()[0]["problem"]


def test_only_one_company_may_use_the_buffer_account(
    real, editor, monkeypatch, two_companies
):
    """Otherwise anybody who registers could post on these pages."""
    monkeypatch.setattr(settings, "buffer_company_id", two_companies[1].id)
    for answer in (channels(editor), choose(editor)):
        assert answer.status_code == 409
        assert "Gamma" not in answer.text and str(two_companies[1].id) not in answer.text
    monkeypatch.setattr(settings, "buffer_company_id", None)
    assert f"BUFFER_COMPANY_ID={two_companies[0].id}" in channels(editor).json()["detail"]
    monkeypatch.setattr(settings, "buffer_api_key", SecretStr(""))
    assert "BUFFER_API_KEY" in channels(editor).json()["detail"]


# Posting


@pytest.fixture
def planned(real, editor, approved, clock):
    """A post on the real page that is due now."""
    choose(editor)
    content = approved("facebook", caption="Fresh bread", is_sample=False)
    return schedule(editor, content, None).json()


def the_post(db):
    db.expire_all()
    return db.scalar(select(Post))


def test_a_real_post_from_start_to_end(real, planned, db, run, clock, editor):
    assert not planned["is_mock"]
    real.state = {"status": "sending", "externalLink": None, "error": None}
    run()
    [order] = real.posts
    assert order == {
        "channelId": "page-1",
        "text": "Fresh bread",
        "schedulingType": "automatic",
        "mode": "shareNow",
        "assets": [],
        "metadata": {"facebook": {"type": "post"}},
    }
    # On its way: not published yet, and never sent a second time.
    for minutes in (1, 2):
        clock(NOW + timedelta(minutes=minutes))
        run()
        assert the_post(db).status is S.PUBLISHING
    real.state = SENT
    clock(NOW + timedelta(minutes=3))
    run()
    post = the_post(db)
    assert (post.status, post.url) == (S.PUBLISHED, "https://facebook.com/1")
    assert len(real.posts) == 1


def test_a_picture_on_instagram(real, editor, draft, topic, clock, run, db):
    choose(editor, "instagram", "ig-1")
    content = draft("instagram", caption="Fresh bread", is_sample=False)
    content = use(editor, content, upload(editor, topic).json()).json()
    [content] = judge(editor, [send(editor, content).json()], "approved").json()
    schedule(editor, content, None)
    real.upload = (201, {"id": "asset-1", "status": "processing"})
    real.assets = ["processing", "ready"]
    run()
    [(headers, sent)] = real.uploads
    assert sent == JPG and headers["Upload-Length"] == str(len(JPG))
    name, organization = headers["Upload-Metadata"].split(",")
    assert base64.b64decode(name.split()[1]).endswith(b".jpg")
    assert base64.b64decode(organization.split()[1]) == b"org-1"
    [order] = real.posts
    assert order["assets"] == [{"image": {"id": "asset-1"}}]
    assert order["metadata"] == {"instagram": {"type": "post", "shouldShareToFeed": True}}


def refusal(status, code):
    errors = [{"message": "secret detail", "extensions": {"code": code}}]
    return httpx.Response(status, json={"data": None, "errors": errors})


@pytest.mark.parametrize(
    ("answer", "status", "is_uncertain"),
    [
        ({"__typename": "InvalidInputError", "message": "Too long"}, S.FAILED, False),
        ({"__typename": "LimitReachedError", "message": "Ten"}, S.FAILED, False),
        ({"__typename": "UnexpectedError", "message": "Oh"}, S.FAILED, True),
        ({"__typename": "RestProxyError", "message": "Oh"}, S.FAILED, True),
        (refusal(401, "UNAUTHORIZED"), S.FAILED, False),
        (refusal(200, "FORBIDDEN"), S.FAILED, False),
        (refusal(200, "UNEXPECTED"), S.FAILED, True),
        (httpx.Response(502, text="Bad gateway"), S.FAILED, True),
        (httpx.ReadTimeout("slow"), S.FAILED, True),
        (refusal(429, "RATE_LIMIT_EXCEEDED"), S.SCHEDULED, False),
        (httpx.ConnectError("offline"), S.SCHEDULED, False),
    ],
)
def test_only_a_certain_refusal_is_tried_again(
    real, planned, db, run, clock, answer, status, is_uncertain
):
    real.created = answer
    run()
    post = the_post(db)
    assert (post.status, post.is_uncertain) == (status, is_uncertain)
    assert "secret" not in post.error and "test-key" not in post.error
    if status is S.FAILED:
        clock(NOW + timedelta(minutes=5))
        run()
        assert len(real.posts) == 1


def test_a_file_that_buffer_refuses(real, editor, draft, topic, clock, run, db):
    choose(editor)
    content = draft("facebook", caption="Fresh bread", is_sample=False)
    content = use(editor, content, upload(editor, topic).json()).json()
    [content] = judge(editor, [send(editor, content).json()], "approved").json()
    schedule(editor, content, None)
    real.upload = (415, {})
    run()
    post = the_post(db)
    assert post.status is S.FAILED and not post.is_uncertain
    assert real.posts == []


def test_when_the_platform_refuses_it_later(real, planned, db, run, clock, editor):
    real.state = {"status": "error", "error": {"message": "Bad picture"}}
    run()
    clock(NOW + timedelta(minutes=1))
    run()
    post = the_post(db)
    assert post.status is S.FAILED and not post.is_uncertain
    assert "Bad picture" in post.error
    # A person tries again: this is a new post at Buffer.
    [failed] = posts(editor, "attention")
    real.created = real.created | {"post": {"id": "post-2"}}
    assert again(editor, failed, None).status_code == 200
    run()
    assert the_post(db).external_id == "post-2"


def test_an_approval_at_buffer_needs_a_person(real, planned, db, run, clock):
    real.state = {"status": "needs_approval"}
    run()
    clock(NOW + timedelta(minutes=1))
    run()
    assert the_post(db).is_uncertain


def test_when_it_is_on_its_way_for_too_long(real, planned, db, run, clock):
    real.state = {"status": "sending"}
    run()
    clock(NOW + timedelta(minutes=31))
    run()
    post = the_post(db)
    assert post.status is S.FAILED and post.is_uncertain


def test_another_account_never_gets_the_post(real, planned, db, run, editor):
    """Somebody chose another page after the post was planned."""
    disconnect(editor, "facebook", accounts(editor)["facebook"]["version"])
    real.channels.append(PAGE | {"id": "page-2", "displayName": "Other page"})
    assert choose(editor, channel_id="page-2").status_code == 200
    run()
    assert "Another account" in the_post(db).error
    assert real.posts == []


def test_a_mock_post_never_becomes_real(
    editor, approved, clock, run, db, monkeypatch, two_companies
):
    connect(editor, "facebook")
    schedule(editor, approved("facebook"), None)

    def never(*_, **__):
        raise AssertionError("Something was sent")

    monkeypatch.setattr(httpx, "post", never)
    monkeypatch.setattr(settings, "social_mode_default", "buffer")
    run()
    assert "belongs to a mock account" in the_post(db).error


def test_a_real_account_takes_the_place_of_a_mock(
    real, editor, approved, clock, run, db, monkeypatch
):
    monkeypatch.setattr(settings, "social_mode_default", "mock")
    connect(editor, "facebook")
    schedule(editor, approved("facebook"), None)
    monkeypatch.setattr(settings, "social_mode_default", "buffer")
    assert choose(editor).status_code == 200
    page = accounts(editor)["facebook"]
    assert (page["name"], page["is_mock"]) == ("Gamma Bakery", False)
    run()
    assert the_post(db).status is PostStatus.FAILED and real.posts == []
    assert choose(editor).status_code == 409  # not in the place of a real one


def test_a_sample_is_never_posted_for_real(real, editor, approved, clock, run, db):
    choose(editor)
    schedule(editor, approved("facebook"), None)
    run()
    assert "only a sample" in the_post(db).error
    assert real.posts == []


def test_a_real_post_is_not_sent_for_another_company(
    real, planned, run, db, monkeypatch, two_companies
):
    monkeypatch.setattr(settings, "buffer_company_id", two_companies[1].id)
    run()
    assert the_post(db).status is S.FAILED
    assert real.posts == []


# Numbers


@pytest.fixture
def measure(new_app_session, monkeypatch, clock):
    monkeypatch.setattr(post_numbers, "CompanySession", lambda _: new_app_session())

    def once(moment):
        monkeypatch.setattr(post_numbers, "utc_now", lambda: moment)
        post_numbers.update(None)

    return once


def test_numbers_of_a_real_post(real, planned, run, db, clock, measure, editor):
    run()
    clock(NOW + timedelta(minutes=1))
    run()
    measure(NOW + timedelta(hours=1))  # the platform has not reported yet
    assert db.scalars(select(PostMetric)).all() == []
    given = {"impressions": 120, "reactions": 7, "likes": 5, "engagementRate": 5.8}
    real.numbers["post-1"] = {
        "metricsUpdatedAt": "2027-01-21T03:00:00.000Z",
        "metrics": [{"type": name, "value": value} for name, value in given.items()],
    }
    measure(NOW + timedelta(hours=2))  # too early to ask again
    assert db.scalars(select(PostMetric)).all() == []
    for hours, seen in ((14, 120), (27, 200)):
        real.numbers["post-1"]["metrics"][0]["value"] = seen
        measure(NOW + timedelta(hours=hours))
        db.expire_all()
        rows = {row.metric: row for row in db.scalars(select(PostMetric))}
        # Nothing is added for what was not reported.
        assert {m: r.value for m, r in rows.items()} == {
            Metric.VIEWS: seen,
            Metric.LIKES: 7,
        }
        assert rows[Metric.VIEWS].measured_at == datetime(2027, 1, 21, 3, tzinfo=UTC)
    db.execute(Post.__table__.update().values(numbers_checked_at=None))
    real.numbers["post-1"]["metrics"][0]["value"] = 999
    measure(NOW + timedelta(days=32))  # older posts do not change any more
    db.expire_all()
    assert 999 not in db.scalars(select(PostMetric.value)).all()


def test_numbers_when_buffer_has_a_problem(
    real, planned, run, db, clock, measure, monkeypatch
):
    run()
    clock(NOW + timedelta(minutes=1))
    run()

    def broken(*_, **__):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx, "post", broken)
    measure(NOW + timedelta(hours=1))
    assert the_post(db).numbers_checked_at == NOW + timedelta(hours=1)


def test_mock_mode_asks_nobody(monkeypatch):
    def never(*_, **__):
        raise AssertionError("Something was sent")

    monkeypatch.setattr(httpx, "post", never)
    assert social.channels(Platform.FACEBOOK, None) == []
    order = social.Post(Platform.FACEBOOK, None, "Hello", [])
    assert social.publish(order, is_mock=True) == social.Posted(None)
    post_numbers.update(None)
