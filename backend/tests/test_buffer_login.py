"""Each company's own sign-in at Buffer. Its answers are made up: nothing is sent."""

import base64
import hashlib
import http.client
import ssl
import threading
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select

import https_callback
from app import buffer, buffer_login, post_numbers
from app.config import settings
from app.models import (
    BufferConnection,
    Post,
    PostMetric,
    PostStatus,
    Role,
    utc_now,
)
from tests.test_buffer import FakeBuffer, channels, choose, the_post
from tests.test_publishing import (  # noqa: F401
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
    written,
)

CALLBACK = "/api/accounts/buffer/callback"


class FakeSignIn(FakeBuffer):
    """Gives a new pair of tokens each time, like Buffer."""

    def __init__(self):
        super().__init__()
        self.asked, self.seen, self.answer = [], [], None

    def post(self, url, *, data=None, headers=None, timeout=None, **rest):
        if url != buffer_login.TOKEN_URL:
            self.seen.append(headers["Authorization"])
            headers = headers | {"Authorization": "Bearer test-key"}
            return super().post(url, headers=headers, timeout=timeout, **rest)
        self.asked.append(data)
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer:
            return self.answer
        number = len(self.asked)
        tokens = {"access_token": f"access-{number}", "refresh_token": f"refresh-{number}"}
        return httpx.Response(200, json=tokens | {"expires_in": 3600})


@pytest.fixture
def signing(monkeypatch):
    fake = FakeSignIn()
    monkeypatch.setattr(httpx, "post", fake.post)
    monkeypatch.setattr(buffer.time, "sleep", lambda _: None)
    for name, value in {
        "social_mode_default": "buffer",
        "buffer_client_id": "our-app",
        "buffer_client_secret": SecretStr("app-secret"),
        "token_encryption_key": SecretStr(Fernet.generate_key().decode()),
    }.items():
        monkeypatch.setattr(settings, name, value)
    return fake


def start(client):
    """Presses the button, and returns what Buffer's page is told."""
    answer = client.post("/api/accounts/buffer/sign-in")
    assert answer.status_code == 200, answer.text
    address = urlsplit(answer.json()["url"])
    assert f"{address.scheme}://{address.netloc}{address.path}" == buffer_login.SIGN_IN_URL
    return {name: values[0] for name, values in parse_qs(address.query).items()}


def come_back(client, **query):
    answer = client.get(CALLBACK, params=query, follow_redirects=False)
    assert answer.status_code == 303
    return answer.headers["location"].removeprefix(f"{settings.frontend_url}/accounts?")


def sign_in(client):
    return come_back(client, code="a-code", state=start(client)["state"])


def state(client):
    return client.get("/api/accounts/buffer").json()["state"]


def age(db, **changes):
    db.execute(BufferConnection.__table__.update().values(**changes))
    db.commit()


def test_a_company_signs_in_and_connects_its_page(signing, editor, db):
    assert state(editor) == "signed_out"
    assert "sign in to Buffer first" in channels(editor).json()["detail"]

    told = start(editor)
    assert told["client_id"] == "our-app" and "app-secret" not in str(told)
    assert "offline_access" in told["scope"] and told["code_challenge_method"] == "S256"
    assert come_back(editor, code="a-code", state=told["state"]) == "buffer=done"

    [asked] = signing.asked
    assert asked["code"] == "a-code" and asked["client_secret"] == "app-secret"
    assert asked["redirect_uri"] == told["redirect_uri"]
    digest = hashlib.sha256(asked["code_verifier"].encode()).digest()
    assert told["code_challenge"] == base64.urlsafe_b64encode(digest).decode().strip("=")

    status = editor.get("/api/accounts/buffer")
    assert status.json()["state"] == "signed_in"
    assert "access-1" not in status.text and "refresh-1" not in status.text
    row = db.scalar(select(BufferConnection))
    assert "access-1" not in row.access_token and "refresh-1" not in row.refresh_token
    assert choose(editor).status_code == 200
    assert not accounts(editor)["facebook"]["is_mock"]
    assert set(signing.seen) == {"Bearer access-1"}


def test_companies_never_share_a_sign_in(signing, editor, sign_in_other, db):
    sign_in(editor)
    assert state(sign_in_other) == "signed_out"
    assert channels(sign_in_other).status_code == 409
    assert sign_in(sign_in_other) == "buffer=done"
    channels(editor)
    channels(sign_in_other)
    assert set(signing.seen[:2]) == {"Bearer access-1"}
    assert set(signing.seen[2:]) == {"Bearer access-2"}
    assert sign_in_other.post("/api/accounts/buffer/sign-out").status_code == 200
    assert state(editor) == "signed_in"


@pytest.fixture
def sign_in_other(two_companies, request):
    create = request.getfixturevalue("sign_in")
    return create(Role.COMPANY_ADMIN, two_companies[1])


def test_only_the_browser_that_started_can_finish(signing, editor, sign_in_other, db):
    told = start(editor)
    assert come_back(editor, code="a-code", state="another") == "buffer=failed"
    # The cookie is gone after one try, also for the right answer.
    assert come_back(editor, code="a-code", state=told["state"]) == "buffer=failed"
    # Somebody of another company, even with the cookie of the first one.
    told = start(editor)
    for cookie in editor.cookies.jar:
        if cookie.name == "buffer_sign_in":
            sign_in_other.cookies.set(cookie.name, cookie.value.strip('"'))
    answer = come_back(sign_in_other, code="a-code", state=told["state"])
    assert answer == "buffer=failed"
    assert signing.asked == [] and db.scalar(select(BufferConnection)) is None


def test_when_the_person_or_buffer_says_no(signing, editor, db):
    told = start(editor)
    answer = come_back(editor, error="access_denied", state=told["state"])
    assert answer == "buffer=refused"
    for problem in (
        httpx.Response(400, json={"error": "invalid_grant"}),
        httpx.Response(401, json={"error": "invalid_client"}),
        httpx.Response(200, json={"access_token": "only-one"}),
        httpx.Response(502, text="Bad gateway"),
        httpx.ConnectError("offline"),
    ):
        signing.answer = problem
        assert sign_in(editor) == "buffer=failed"
    assert state(editor) == "signed_out"


def test_a_new_pair_of_tokens_is_saved_each_time(signing, editor, db):
    sign_in(editor)
    for number in (1, 2):
        age(db, expires_at=utc_now() + timedelta(minutes=1))
        assert channels(editor).status_code == 200
        assert signing.asked[-1]["refresh_token"] == f"refresh-{number}"
        assert signing.seen[-1] == f"Bearer access-{number + 1}"
    channels(editor)  # still good, so nobody asks for a new one
    assert len(signing.asked) == 3


def test_when_the_sign_in_has_ended(signing, editor, db):
    sign_in(editor)
    age(db, expires_at=utc_now())
    signing.answer = httpx.ConnectError("offline")  # this is not the end
    assert channels(editor).status_code == 409 and state(editor) == "signed_in"
    signing.answer = httpx.Response(400, json={"error": "invalid_grant"})
    assert "sign in again" in channels(editor).json()["detail"]
    assert state(editor) == "ended"
    asked = len(signing.asked)
    channels(editor)
    assert len(signing.asked) == asked  # an old token is never used twice
    signing.answer = None
    assert sign_in(editor) == "buffer=done" and state(editor) == "signed_in"


def test_tokens_that_cannot_be_read(signing, editor, monkeypatch):
    sign_in(editor)
    other = SecretStr(Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "token_encryption_key", other)
    assert channels(editor).status_code == 409 and state(editor) == "ended"
    monkeypatch.setattr(settings, "token_encryption_key", SecretStr(""))
    answer = editor.post("/api/accounts/buffer/sign-in")
    assert "TOKEN_ENCRYPTION_KEY" in answer.json()["detail"]


def test_signing_out_disconnects_the_real_accounts(signing, editor, db):
    sign_in(editor)
    choose(editor)
    connect(editor, "linkedin")
    answer = editor.post("/api/accounts/buffer/sign-out")
    assert answer.json()["state"] == "signed_out"
    found = accounts(editor)
    assert not found["facebook"]["is_connected"] and found["linkedin"]["is_connected"]
    assert db.scalar(select(BufferConnection)) is None
    assert editor.post("/api/accounts/buffer/sign-out").status_code == 404


def test_the_company_of_the_key_needs_no_sign_in(
    signing, editor, monkeypatch, two_companies
):
    monkeypatch.setattr(settings, "buffer_api_key", SecretStr("own-key"))
    monkeypatch.setattr(settings, "buffer_company_id", two_companies[0].id)
    assert state(editor) == "key"
    assert editor.post("/api/accounts/buffer/sign-in").status_code == 409
    assert channels(editor).status_code == 200
    assert set(signing.seen) == {"Bearer own-key"}


def test_when_it_is_not_set_up(signing, editor, monkeypatch):
    monkeypatch.setattr(settings, "buffer_client_id", "")
    assert state(editor) == "not_offered"
    assert editor.post("/api/accounts/buffer/sign-in").status_code == 409
    monkeypatch.setattr(settings, "buffer_client_id", "our-app")
    monkeypatch.setattr(settings, "social_mode_default", "mock")
    assert state(editor) == "not_offered"


@pytest.fixture
def planned(signing, editor, approved, clock):
    sign_in(editor)
    choose(editor)
    return schedule(
        editor, approved("facebook", caption="Fresh bread", is_sample=False), None
    ).json()


def test_a_post_with_the_sign_in(
    signing, planned, db, run, clock, new_app_session, monkeypatch
):
    age(db, expires_at=utc_now())
    run()
    assert signing.seen[-1] == "Bearer access-2"
    now = db.scalar(select(Post.next_try_at))
    clock(now)
    run()
    assert the_post(db).status is PostStatus.PUBLISHED
    assert [order["text"] for order in signing.posts] == ["Fresh bread"]
    # Buffer gives no numbers to an app, so nobody asks and nothing is made up.
    monkeypatch.setattr(post_numbers, "CompanySession", lambda _: new_app_session())
    asked = len(signing.seen)
    post_numbers.update(None)
    assert len(signing.seen) == asked
    assert db.scalars(select(PostMetric)).all() == []


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (httpx.ConnectError("offline"), PostStatus.SCHEDULED),
        (httpx.Response(400, json={"error": "invalid_grant"}), PostStatus.FAILED),
    ],
)
def test_a_post_when_the_sign_in_does_not_work(
    signing, planned, db, run, answer, status
):
    age(db, expires_at=utc_now())
    signing.answer = answer
    run()
    post = the_post(db)
    assert post.status is status and not post.is_uncertain
    assert signing.posts == []


def test_when_buffer_refuses_the_token(signing, editor, monkeypatch):
    sign_in(editor)
    refused = httpx.Response(401, json={"errors": [{"message": "no"}]})
    signing.post = lambda *_, **__: refused
    monkeypatch.setattr(httpx, "post", signing.post)
    assert "sign in" in channels(editor).json()["detail"]


def test_the_browser_comes_back_over_https(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "frontend_url", "http://localhost:5173")
    file = tmp_path / "certs" / "localhost.pem"
    server = https_callback.make_server(0, file)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        trusted = ssl.create_default_context(cafile=str(file))

        def ask(path):
            visit = http.client.HTTPSConnection(
                "localhost", server.server_address[1], context=trusted, timeout=10
            )
            visit.request("GET", path)
            answer = visit.getresponse()
            visit.close()
            return answer.status, answer.headers["Location"]

        assert ask(f"{CALLBACK}?code=a&state=b") == (
            303,
            f"http://localhost:5173{CALLBACK}?code=a&state=b",
        )
        assert ask("/anything") == (404, None)
    finally:
        server.shutdown()
        server.server_close()
    assert https_callback.is_usable(file)
