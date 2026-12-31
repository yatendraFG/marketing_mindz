from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.auth import SESSION_COOKIE
from app.config import settings
from app.database import get_db
from app.main import app
from app.models import (
    AuditLog,
    Company,
    CompanyStatus,
    LoginAttempt,
    LoginSession,
    Membership,
    User,
    utc_now,
)
from app.tenancy import CompanySession

PASSWORD = "correct-horse-battery"
NEW_COMPANY = {
    "company_name": "Sunrise Bakery",
    "full_name": "Asha Rao",
    "email": "asha@example.com",
    "password": PASSWORD,
}


def register(client, **changes):
    return client.post("/api/auth/register", json=NEW_COMPANY | changes)


def login(client, email="asha@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def actions(db):
    return db.scalars(select(AuditLog.action).order_by(AuditLog.id)).all()


def test_registration_creates_a_company_admin_who_is_signed_in(browser, db):
    client = browser()
    response = register(client)

    assert response.status_code == 201
    account = client.get("/api/auth/me").json()
    assert account == response.json()
    assert account["user"]["email"] == "asha@example.com"
    assert account["user"]["is_super_admin"] is False
    assert account["company"]["name"] == "Sunrise Bakery"
    assert account["role"] == "company_admin"
    assert actions(db) == ["company_registered"]


def test_passwords_and_session_tokens_are_stored_only_as_hashes(browser, db):
    client = browser()
    register(client)

    assert db.scalar(select(User.password_hash)).startswith("$argon2id$")
    assert db.scalar(select(LoginSession.token_hash)) != client.cookies[SESSION_COOKIE]


def test_the_cookie_is_protected(browser):
    cookie = register(browser()).headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=604800" in cookie


def test_the_cookie_needs_https_once_live(browser, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    assert "secure" in register(browser()).headers["set-cookie"].lower()


def test_an_email_can_register_only_once(browser, db):
    register(browser())
    response = register(browser(), email="ASHA@Example.com", company_name="Other")

    assert response.status_code == 409
    assert db.scalar(select(func.count()).select_from(Company)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"password": "too-short"},
        {"password": "x" * 129},
        {"email": "not-an-email"},
        {"company_name": "   "},
        {"full_name": "x" * 201},
    ],
)
def test_invalid_registrations_are_refused(browser, db, changes):
    assert register(browser(), **changes).status_code == 422
    assert db.scalar(select(func.count()).select_from(User)) == 0


def test_error_messages_never_repeat_the_password(browser):
    response = register(browser(), password="my-secret")
    assert response.json()["detail"][0]["field"] == "password"
    assert "my-secret" not in response.text


def test_login_works_with_any_capital_letters_in_the_email(browser):
    register(browser())
    client = browser()

    assert login(client, "ASHA@example.com").status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_wrong_password_and_unknown_email_look_the_same(browser, db):
    register(browser())
    wrong = login(browser(), password="wrong-password")
    unknown = login(browser(), "nobody@example.com")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    failed = db.scalars(select(AuditLog).where(AuditLog.action == "login_failed")).all()
    assert [entry.details for entry in failed] == [{"email": "asha@example.com"}, None]
    assert failed[0].company_id is not None


def test_logout_ends_the_session_on_the_server(browser, db):
    client = browser()
    register(client)
    stolen_cookie = client.cookies[SESSION_COOKIE]

    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    thief = browser()
    thief.cookies.set(SESSION_COOKIE, stolen_cookie)
    assert thief.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/logout").status_code == 204  # harmless twice
    assert actions(db) == ["company_registered", "logout"]


def test_login_expires_after_seven_days(browser, db):
    client = browser()
    register(client)
    expires = db.scalar(select(LoginSession.expires_at))
    assert timedelta(days=6, hours=23) < expires - utc_now() <= timedelta(days=7)

    db.execute(update(LoginSession).values(expires_at=utc_now()))
    assert client.get("/api/auth/me").status_code == 401


def test_visitors_without_a_valid_cookie_are_refused(browser):
    client = browser()
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set(SESSION_COOKIE, "made-up")
    assert client.get("/api/auth/me").status_code == 401


def test_five_wrong_passwords_cause_a_wait_even_for_the_right_one(browser, db):
    register(browser())
    client = browser()
    for _ in range(5):
        assert login(client, password="wrong-password").status_code == 401

    blocked = login(client)
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 900
    assert login(client, "someone-else@example.com").status_code == 401

    # After the wait the user gets a fresh start.
    db.execute(
        text("UPDATE login_attempts SET attempted_at = attempted_at - INTERVAL 15 MINUTE")
    )
    assert login(client, password="wrong-password").status_code == 401
    assert login(client).status_code == 200


def test_a_successful_login_resets_the_count(browser):
    register(browser())
    client = browser()
    for _ in range(2):
        for _ in range(4):
            assert login(client, password="wrong-password").status_code == 401
        assert login(client).status_code == 200


def test_simultaneous_guesses_cannot_pass_the_limit(test_engine):
    """Uses real separate connections, so it cleans up after itself."""

    def separate_sessions():
        with CompanySession(test_engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = separate_sessions
    try:
        with ThreadPoolExecutor(8) as pool:
            codes = list(
                pool.map(
                    lambda _: login(TestClient(app), "target@example.com").status_code,
                    range(16),
                )
            )
    finally:
        app.dependency_overrides.clear()
        with Session(test_engine) as session:
            session.execute(delete(LoginAttempt))
            session.execute(delete(AuditLog))
            session.commit()
    assert set(codes) == {401, 429}
    assert codes.count(401) <= 5


def test_a_suspended_company_is_locked_out_at_once(browser, db):
    client = browser()
    register(client)
    db.execute(update(Company).values(status=CompanyStatus.SUSPENDED))

    assert client.get("/api/auth/me").status_code == 403
    assert login(browser()).status_code == 403


def test_a_removed_member_is_locked_out_at_once(browser, db):
    client = browser()
    register(client)
    db.execute(delete(Membership))

    assert client.get("/api/auth/me").status_code == 403
    assert login(browser()).status_code == 403


def test_other_websites_cannot_send_changes(browser):
    client = browser()
    client.headers["origin"] = "http://other-site.example"
    assert register(client).status_code == 403

    client.headers["origin"] = settings.frontend_url
    assert register(client).status_code == 201
