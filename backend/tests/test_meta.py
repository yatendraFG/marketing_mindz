"""Facebook through our own app at Meta. Its answers are made up: nothing is sent."""

import hashlib
import hmac
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select, text

from app import buffer, meta, meta_login, post_numbers, vault
from app.config import settings
from app.models import (
    AuditLog,
    MetaConnection,
    Post,
    PostMetric,
    PostStatus,
    Role,
)
from tests.test_buffer import NOW, channels, choose, the_post
from tests.test_publishing import (  # noqa: F401
    JPG,
    account,
    accounts,
    approved,
    clock,
    connect,
    draft,
    editor,
    fixed_day,
    judge,
    run,
    schedule,
    send,
    topic,
    upload,
    use,
    written,
)

S = PostStatus
CALLBACK = "/api/accounts/meta/callback"
PAGE = "meta:11"


def problem(code, status=400, subcode=None):
    error = {"code": code, "error_subcode": subcode, "message": "secret detail"}
    return httpx.Response(status, json={"error": error})


class FakeMeta:
    """Keeps what it was asked. An answer can also be an exception."""

    def __init__(self):
        self.pages = [self.page("11", "Gamma Bakery"), self.page("12", "Second Page")]
        self.granted = list(meta.SCOPES)
        self.answers = {}  # by the last part of the address
        self.asked, self.posts, self.files = [], [], []
        self.signed_in = 0

    @staticmethod
    def page(page_id, name, tasks=("CREATE_CONTENT", "MANAGE")):
        row = {"id": page_id, "name": name, "tasks": list(tasks)}
        return row | {"access_token": f"page-token-{page_id}"}

    def request(self, method, url, *, timeout, params=None, data=None, files=None):
        name = url.rsplit("/", 1)[1]
        given = params or data
        self.asked.append((method, url, given))
        if name != "access_token":
            token, secret = given["access_token"].encode(), b"app-secret"
            proof = hmac.new(secret, token, hashlib.sha256).hexdigest()
            assert given["appsecret_proof"] == proof
        if files:
            sent = files["source"]
            self.files.append((name, sent[0], sent[1].read(), sent[2], given))
        answer = self.answers.get(name)
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            if isinstance(answer, httpx.Response):
                return answer
            return httpx.Response(200, json=answer)
        if name == "access_token":
            if "code" in given:
                return httpx.Response(200, json={"access_token": "short"})
            assert given["fb_exchange_token"] == "short"
            self.signed_in += 1
            return httpx.Response(200, json={"access_token": f"person-{self.signed_in}"})
        if name == "permissions":
            rows = [{"permission": p, "status": "granted"} for p in self.granted]
            return httpx.Response(200, json={"data": rows})
        if name == "accounts":
            return httpx.Response(200, json={"data": self.pages})
        if name == "feed":
            self.posts.append((url, given))
            return httpx.Response(200, json={"id": "11_99"})
        if name in ("photos", "videos"):
            return httpx.Response(200, json={"id": f"file-{len(self.files)}"})
        if name == "11_99":
            link = "https://www.facebook.com/11/posts/99"
            return httpx.Response(200, json={"permalink_url": link})
        raise AssertionError(url)


@pytest.fixture
def real(monkeypatch):
    fake = FakeMeta()

    def never(*_, **__):
        raise AssertionError("Buffer was asked")

    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setattr(httpx, "post", never)
    for name, value in {
        "social_mode_default": "real",
        "meta_app_id": "our-app",
        "meta_app_secret": SecretStr("app-secret"),
        "token_encryption_key": SecretStr(Fernet.generate_key().decode()),
    }.items():
        monkeypatch.setattr(settings, name, value)
    return fake


@pytest.fixture
def other(two_companies, sign_in):
    return sign_in(Role.COMPANY_ADMIN, two_companies[1])


def start(client):
    """Presses the button, and returns what Facebook's page is told."""
    answer = client.post("/api/accounts/meta/sign-in")
    assert answer.status_code == 200, answer.text
    address = urlsplit(answer.json()["url"])
    assert f"{address.scheme}://{address.netloc}{address.path}" == meta.DIALOG
    return {name: values[0] for name, values in parse_qs(address.query).items()}


def come_back(client, **query):
    answer = client.get(CALLBACK, params=query, follow_redirects=False)
    assert answer.status_code == 303
    return answer.headers["location"].removeprefix(f"{settings.frontend_url}/accounts?")


def finish(client):
    return come_back(client, code="a-code", state=start(client)["state"])


def state(client):
    return client.get("/api/accounts/meta").json()["state"]


# Connecting


def test_a_company_connects_its_own_page(real, editor, db):
    assert state(editor) == "signed_out"
    assert "connect Facebook first" in channels(editor).json()["detail"]
    told = start(editor)
    assert told["client_id"] == "our-app" and told["response_type"] == "code"
    assert set(told["scope"].split(",")) == set(meta.SCOPES)
    assert "app-secret" not in str(told)
    answer = come_back(editor, code="a-code", state=told["state"])
    assert answer == "facebook=done"
    exchange = real.asked[0][2]
    assert exchange["redirect_uri"] == told["redirect_uri"]
    assert exchange["code"] == "a-code" and exchange["client_secret"] == "app-secret"

    found = channels(editor)
    assert [row["name"] for row in found.json()] == ["Gamma Bakery", "Second Page"]
    chosen = choose(editor, channel_id=PAGE)
    assert chosen.status_code == 200, chosen.text
    page = accounts(editor)["facebook"]
    assert page["is_connected"] and not page["is_mock"] and page["name"] == "Gamma Bakery"
    # Instagram is not built for this way, so it stays a mock.
    assert not accounts(editor)["instagram"]["can_be_real"]
    status = editor.get("/api/accounts/meta")
    assert status.json()["state"] == "signed_in" and not status.json()["is_live"]

    row = db.scalar(select(MetaConnection))
    saved = f"{row.person_token} {row.page_token}"
    assert vault.decrypt(row.page_token) == "page-token-11"
    log = str([entry.details for entry in db.scalars(select(AuditLog))])
    for shown in (saved, found.text, chosen.text, status.text, log):
        assert "page-token" not in shown and "person-1" not in shown


def test_an_app_with_a_configuration(real, editor, monkeypatch):
    monkeypatch.setattr(settings, "meta_config_id", "777")
    told = start(editor)
    assert told["config_id"] == "777" and "scope" not in told


def test_companies_never_share_a_page(real, editor, other):
    finish(editor)
    choose(editor, channel_id=PAGE)
    assert state(other) == "signed_out"
    assert channels(other).status_code == 409
    assert choose(other, channel_id=PAGE).status_code == 409
    assert finish(other) == "facebook=done"
    assert other.post("/api/accounts/meta/sign-out").status_code == 200
    assert state(editor) == "signed_in"
    assert accounts(editor)["facebook"]["is_connected"]


def test_only_the_browser_that_started_can_finish(real, editor, other, db):
    told = start(editor)
    assert come_back(editor, code="a-code", state="another") == "facebook=failed"
    # The cookie is gone after one try, also for the right answer.
    assert come_back(editor, code="a-code", state=told["state"]) == "facebook=failed"
    told = start(editor)
    for cookie in editor.cookies.jar:
        if cookie.name == "meta_sign_in":
            other.cookies.set(cookie.name, cookie.value.strip('"'))
    answer = come_back(other, code="a-code", state=told["state"])
    assert answer == "facebook=failed"
    assert real.asked == [] and db.scalar(select(MetaConnection)) is None


def test_a_ticket_of_buffer_does_not_open_facebook(real):
    ticket = vault.ticket("buffer", 1, 2)
    with pytest.raises(vault.Unreadable):
        vault.note_of(ticket.secret, ticket.state, meta_login.PURPOSE, 1, 2)
    assert vault.note_of(ticket.secret, ticket.state, "buffer", 1, 2) == ""


def test_when_the_person_or_facebook_says_no(real, editor):
    told = start(editor)
    answer = come_back(editor, error="access_denied", state=told["state"])
    assert answer == "facebook=refused"
    real.granted = ["pages_show_list", "pages_read_engagement"]
    assert finish(editor) == "facebook=incomplete"
    real.granted = list(meta.NEEDED)  # without the numbers it still works
    for answer in (
        problem(100),
        problem(1, 500),
        httpx.Response(502, text="Bad gateway"),
        httpx.Response(200, json={}),
        httpx.ConnectError("offline"),
    ):
        real.answers = {"access_token": answer}
        assert finish(editor) == "facebook=failed"
    assert state(editor) == "signed_out"
    real.answers = {}
    assert finish(editor) == "facebook=done"


def test_a_page_where_the_person_may_not_post(real, editor):
    real.pages = [real.page("11", "Gamma Bakery", ["ANALYZE"])]
    finish(editor)
    assert "may not create posts" in channels(editor).json()[0]["problem"]
    assert choose(editor, channel_id=PAGE).status_code == 409
    assert choose(editor, channel_id="meta:999").status_code == 422


def test_many_pages_come_in_several_lists(real, editor, monkeypatch):
    def request(method, url, *, params=None, **rest):
        if url.endswith("/accounts"):
            is_second = params.get("after") == "here"
            body = {"data": [real.pages[is_second]]}
            if not is_second:
                body["paging"] = {"next": "yes", "cursors": {"after": "here"}}
            return httpx.Response(200, json=body)
        return real.request(method, url, params=params, **rest)

    monkeypatch.setattr(httpx, "request", request)
    finish(editor)
    assert len(channels(editor).json()) == 2


def test_signing_in_again(real, editor, db):
    finish(editor)
    choose(editor, channel_id=PAGE)
    real.pages[0]["access_token"] = "page-token-new"
    assert finish(editor) == "facebook=done"
    db.expire_all()
    row = db.scalar(select(MetaConnection))
    assert vault.decrypt(row.page_token) == "page-token-new"
    assert accounts(editor)["facebook"]["is_connected"]
    # Somebody else signs in, who has nothing to do with this Page.
    del real.pages[0]
    assert finish(editor) == "facebook=done"
    db.expire_all()
    assert db.scalar(select(MetaConnection.page_token)) is None
    assert not accounts(editor)["facebook"]["is_connected"]


def test_signing_out_disconnects_the_page(real, editor, db):
    finish(editor)
    choose(editor, channel_id=PAGE)
    connect(editor, "linkedin")
    assert editor.post("/api/accounts/meta/sign-out").json()["state"] == "signed_out"
    found = accounts(editor)
    assert not found["facebook"]["is_connected"] and found["linkedin"]["is_connected"]
    assert db.scalar(select(MetaConnection)) is None
    assert editor.post("/api/accounts/meta/sign-out").status_code == 404


def test_when_it_is_not_set_up(real, editor, monkeypatch):
    monkeypatch.setattr(settings, "meta_app_id", "")
    assert state(editor) == "not_offered"
    assert editor.post("/api/accounts/meta/sign-in").status_code == 409
    monkeypatch.setattr(settings, "meta_app_id", "our-app")
    monkeypatch.setattr(settings, "social_mode_default", "mock")
    assert state(editor) == "not_offered"
    monkeypatch.setattr(settings, "social_mode_default", "real")
    monkeypatch.setattr(settings, "token_encryption_key", SecretStr(""))
    answer = editor.post("/api/accounts/meta/sign-in")
    assert "TOKEN_ENCRYPTION_KEY" in answer.json()["detail"]


def test_together_with_buffer(real, editor, monkeypatch, two_companies):
    """The company of the key can use both, and sees which one is which."""
    monkeypatch.setattr(settings, "social_mode_default", "buffer")
    monkeypatch.setattr(settings, "buffer_api_key", SecretStr("own-key"))
    monkeypatch.setattr(settings, "buffer_company_id", two_companies[0].id)
    at_buffer = buffer.Channel("b-1", "Gamma Bakery", "Page", None, "org")
    monkeypatch.setattr(buffer, "channels", lambda *_: [at_buffer])
    assert [row["id"] for row in channels(editor).json()] == ["b-1"]
    finish(editor)
    found = {row["id"]: row["kind"] for row in channels(editor).json()}
    assert found[PAGE] == "Page" and found["b-1"] == "Page through Buffer"
    assert [row["id"] for row in channels(editor, "instagram").json()] == ["b-1"]
    # A problem of one does not hide the other.
    real.answers = {"accounts": problem(190)}
    assert [row["id"] for row in channels(editor).json()] == ["b-1"]
    # Signing out of Facebook leaves the account of Buffer alone.
    choose(editor, channel_id="b-1")
    editor.post("/api/accounts/meta/sign-out")
    assert accounts(editor)["facebook"]["is_connected"]


# Posting


@pytest.fixture
def planned(real, editor, approved, clock):
    """A post on the real Page that is due now."""
    finish(editor)
    assert choose(editor, channel_id=PAGE).status_code == 200
    content = approved("facebook", caption="Fresh bread", is_sample=False)
    return schedule(editor, content, None).json()


def with_file(client, draft, topic, *names):
    finish(client)
    choose(client, channel_id=PAGE)
    content = draft("facebook", caption="Fresh bread", is_sample=False)
    content = use(client, content, *names).json()
    [content] = judge(client, [send(client, content).json()], "approved").json()
    return schedule(client, content, None)


def test_a_post_from_start_to_end(real, planned, db, run, clock):
    run()
    [(url, given)] = real.posts
    assert url == f"{meta.URL}/11/feed" and given["message"] == "Fresh bread"
    assert given["access_token"] == "page-token-11"
    assert the_post(db).status is S.PUBLISHING
    clock(NOW + timedelta(minutes=1))
    run()
    post = the_post(db)
    assert post.status is S.PUBLISHED
    assert post.url == "https://www.facebook.com/11/posts/99"
    assert len(real.posts) == 1


def test_a_post_without_its_address_is_still_published(real, planned, db, run, clock):
    real.answers = {"11_99": problem(10)}
    run()
    clock(NOW + timedelta(minutes=1))
    run()
    assert (the_post(db).status, the_post(db).url) == (S.PUBLISHED, None)


def test_a_picture(real, editor, draft, topic, clock, run, db):
    with_file(editor, draft, topic, upload(editor, topic).json())
    run()
    [(kind, name, sent, mime, given)] = real.files
    assert kind == "photos" and sent == JPG and mime == "image/jpeg"
    assert given["published"] == "false" and name.endswith(".jpeg")
    [(_, given)] = real.posts
    assert json.loads(given["attached_media[0]"]) == {"media_fbid": "file-1"}


def test_a_picture_that_does_not_arrive(real, editor, draft, topic, clock, run, db):
    with_file(editor, draft, topic, upload(editor, topic).json())
    real.answers = {"photos": httpx.ReadTimeout("slow")}
    run()
    post = the_post(db)
    assert post.status is S.SCHEDULED and not post.is_uncertain  # tried again
    assert real.posts == []


def test_a_video(real, tmp_path):
    file = tmp_path / "video"
    file.write_bytes(b"\0\0\0\x18ftypmp42 film")
    made = meta.create(PAGE, "page-token-11", "Our oven", [file])
    assert made == "meta:video:file-1" and real.posts == []
    assert real.asked[0][1] == f"{meta.VIDEO_URL}/11/videos"
    assert real.files[0][4]["description"] == "Our oven"
    for status, is_sent in (("processing", False), ("ready", True)):
        answer = {"status": {"video_status": status}, "permalink_url": "/11/videos/1/"}
        real.answers = {"file-1": answer}
        found = meta.state(made, "page-token-11")
        assert found.is_sent is is_sent and found.error is None
        assert found.url == "https://www.facebook.com/11/videos/1/"
    real.answers = {"file-1": {"status": {"video_status": "error"}}}
    assert meta.state(made, "page-token-11").error
    # When it is not said, nobody guesses.
    real.answers = {"file-1": {}}
    assert meta.state(made, "page-token-11") == meta.State(False)
    with pytest.raises(meta.Problem):
        meta.create(PAGE, "page-token-11", "Two", [file, file])


@pytest.mark.parametrize(
    ("answer", "status", "is_uncertain"),
    [
        (problem(190, 401, 460), S.FAILED, False),
        (problem(200, 403), S.FAILED, False),
        (problem(10, 403), S.FAILED, False),
        (problem(100), S.FAILED, False),
        (problem(368), S.FAILED, False),
        (problem(506), S.FAILED, False),
        (problem(1, 500), S.FAILED, True),
        (problem(2, 503), S.FAILED, True),
        (problem(99999), S.FAILED, True),
        (httpx.Response(502, text="Bad gateway"), S.FAILED, True),
        (httpx.Response(200, json={"strange": 1}), S.FAILED, True),
        (httpx.ReadTimeout("slow"), S.FAILED, True),
        (problem(32), S.SCHEDULED, False),
        (httpx.ConnectError("offline"), S.SCHEDULED, False),
    ],
)
def test_only_a_certain_refusal_is_tried_again(
    real, planned, db, run, clock, editor, answer, status, is_uncertain
):
    real.answers = {"feed": answer}
    run()
    post = the_post(db)
    assert (post.status, post.is_uncertain) == (status, is_uncertain)
    assert "secret" not in post.error and "token" not in post.error
    has_ended = isinstance(answer, httpx.Response) and answer.status_code == 401
    assert state(editor) == ("ended" if has_ended else "signed_in")
    if status is S.FAILED:
        asked = len(real.asked)
        clock(NOW + timedelta(minutes=5))
        run()
        assert len(real.asked) == asked
    if has_ended:
        assert finish(editor) == "facebook=done" and state(editor) == "signed_in"


def test_another_page_never_gets_the_post(real, planned, db, run, editor):
    version = accounts(editor)["facebook"]["version"]
    editor.post("/api/accounts/facebook/disconnect", json={"version": version})
    assert choose(editor, channel_id="meta:12").status_code == 200
    run()
    assert "Another account" in the_post(db).error and real.posts == []


@pytest.mark.parametrize("name", ["meta_app_id", "social_mode_default"])
def test_when_it_is_switched_off_nothing_goes_out(
    real, planned, db, run, monkeypatch, name
):
    monkeypatch.setattr(settings, name, "" if name == "meta_app_id" else "mock")
    run()
    post = the_post(db)
    assert post.status is S.FAILED and not post.is_uncertain and real.posts == []


# Numbers


@pytest.fixture
def measured(real, planned, db, run, clock, new_app_session, monkeypatch):
    run()
    clock(NOW + timedelta(minutes=1))
    run()
    monkeypatch.setattr(post_numbers, "CompanySession", lambda _: new_app_session())

    def measure():
        db.execute(text("UPDATE posts SET numbers_checked_at = NULL"))
        db.commit()
        post_numbers.update(None)
        db.expire_all()
        return {row.metric.value: row.value for row in db.scalars(select(PostMetric))}

    return measure


def test_numbers_are_only_what_facebook_says(real, measured, db):
    real.answers = {
        "11_99": {
            "reactions": {"summary": {"total_count": 7}},
            "comments": {"summary": {"total_count": 0}},
        },
        "insights": problem(100),  # such as a small Page
    }
    assert measured() == {"likes": 7, "comments": 0}  # shares were not said
    real.answers["insights"] = {
        "data": [
            {"name": "post_media_view", "values": [{"value": 120}]},
            {"name": "post_clicks", "values": [{"value": 3}]},
            {"name": "another", "values": [{"value": 5}]},
        ]
    }
    real.answers["11_99"] = problem(10)
    assert measured() == {"likes": 7, "comments": 0, "views": 120, "clicks": 3}


def test_numbers_after_the_sign_in_ended(real, measured, editor, db):
    real.answers = {"11_99": problem(190)}
    assert measured() == {}
    assert state(editor) == "ended"
    assert db.scalar(select(Post.status)) is S.PUBLISHED
