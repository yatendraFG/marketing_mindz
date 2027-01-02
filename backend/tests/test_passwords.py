import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, text

import manage
from app.config import settings
from app.models import AuditLog, PasswordReset, Role
from tests.conftest import PASSWORD

NEW_PASSWORD = "a-brand-new-password"


def token_in(link):
    return link.split("#token=")[1].strip()


def ask_link(admin, member):
    return admin.post(f"/api/team/{member.user_id}/reset-link")


def set_password(client, token, password=NEW_PASSWORD):
    return client.post(
        "/api/auth/reset-password", json={"token": token, "password": password}
    )


def login(client, email, password):
    return client.post(
        "/api/auth/login", json={"email": email, "password": password}
    ).status_code


@pytest.fixture
def team(sign_in, two_companies):
    company = two_companies[0]
    admin = sign_in(Role.COMPANY_ADMIN, company, "admin@example.com")
    member = sign_in(Role.VIEWER, company, "member@example.com")
    return admin, member


def test_a_team_member_gets_back_in_with_a_link(team, browser, db):
    admin, member = team
    response = ask_link(admin, member)
    assert response.status_code == 201
    token = token_in(response.json()["url"])
    assert db.scalar(select(PasswordReset.token_hash)) != token

    visitor = browser()
    assert set_password(visitor, token).status_code == 204
    # Old logins and the old password stop working. The admin is unaffected.
    assert member.get("/api/auth/me").status_code == 401
    assert admin.get("/api/auth/me").status_code == 200
    assert login(visitor, "member@example.com", PASSWORD) == 401
    assert login(visitor, "member@example.com", NEW_PASSWORD) == 200
    actions = [entry["action"] for entry in admin.get("/api/audit-log").json()]
    assert "reset_link_created" in actions
    assert "password_reset" in actions


def test_a_link_works_once_and_only_the_latest_one(team, browser):
    old = token_in(ask_link(*team).json()["url"])
    new = token_in(ask_link(*team).json()["url"])
    visitor = browser()

    assert set_password(visitor, old).status_code == 400
    assert set_password(visitor, new, "short").status_code == 422
    assert set_password(visitor, new).status_code == 204
    assert set_password(visitor, new).status_code == 400
    assert set_password(visitor, "made-up").status_code == 400


def test_a_link_stops_working_after_24_hours(team, browser, db):
    token = token_in(ask_link(*team).json()["url"])
    db.execute(
        text("UPDATE password_resets SET expires_at = expires_at - INTERVAL 24 HOUR")
    )
    db.commit()
    assert set_password(browser(), token).status_code == 400


def test_a_reset_ends_the_wait_after_wrong_passwords(team, browser):
    visitor = browser()
    for _ in range(5):
        login(visitor, "member@example.com", "wrong-password")
    assert login(visitor, "member@example.com", PASSWORD) == 429

    set_password(visitor, token_in(ask_link(*team).json()["url"]))
    assert login(visitor, "member@example.com", NEW_PASSWORD) == 200


@pytest.mark.parametrize(
    "role", [Role.MARKETING_MANAGER, Role.SOCIAL_MEDIA_MANAGER, Role.VIEWER, None]
)
def test_only_a_company_admin_can_create_links(sign_in, two_companies, team, role):
    client = sign_in(role, two_companies[0])
    assert ask_link(client, team[1]).status_code == 403


def test_no_links_for_other_companies_or_company_admins(sign_in, two_companies, team):
    outsider = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert ask_link(outsider, team[1]).status_code == 404
    second_admin = sign_in(Role.COMPANY_ADMIN, two_companies[0])
    assert ask_link(second_admin, team[0]).status_code == 403


def test_the_command_on_this_pc_helps_a_company_admin(
    team, browser, new_app_session, db
):
    with new_app_session() as session:
        output = manage.reset_link(session, " ADMIN@example.com ")
    assert set_password(browser(), token_in(output)).status_code == 204
    assert login(browser(), "admin@example.com", NEW_PASSWORD) == 200
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "reset_link_created"))
    assert entry.details == {"email": "admin@example.com", "by": "server PC"}
    assert entry.company_id is not None

    with new_app_session() as session, pytest.raises(SystemExit):
        manage.reset_link(session, "nobody@example.com")


FORGOT = "/api/auth/forgot-password"


@pytest.fixture
def emails(monkeypatch):
    """Answers for Brevo: what would have been sent."""
    sent = []

    def post(url, **request):
        assert url == "https://api.brevo.com/v3/smtp/email"
        assert request["headers"] == {"api-key": "a-key"}
        sent.append(request["json"])
        return httpx.Response(201, json={"messageId": "1"})

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("a-key"))
    monkeypatch.setattr(settings, "mail_from", "sender@example.com")
    return sent


def forgot(client, email):
    return client.post(FORGOT, json={"email": email})


def link_in(email):
    return next(line for line in email["textContent"].splitlines() if "#token=" in line)


def move_back(db, minutes):
    db.execute(
        text(
            "UPDATE password_resets SET expires_at = expires_at - INTERVAL :m MINUTE, "
            "created_at = created_at - INTERVAL :m MINUTE"
        ),
        {"m": minutes},
    )
    db.commit()


def test_a_forgotten_password_is_reset_by_email(team, browser, emails):
    admin, _ = team
    visitor = browser()
    assert visitor.get(FORGOT).json() == {"by_email": True}
    answer = forgot(visitor, " ADMIN@example.com ")
    assert (answer.status_code, answer.content) == (204, b"")

    [email] = emails
    assert email["to"] == [{"email": "admin@example.com"}]
    assert email["sender"]["email"] == "sender@example.com"
    assert link_in(email).startswith(f"{settings.frontend_url}/reset-password#token=")
    assert set_password(visitor, token_in(link_in(email))).status_code == 204
    assert login(visitor, "admin@example.com", NEW_PASSWORD) == 200
    entries = visitor.get("/api/audit-log").json()
    created = next(e for e in entries if e["action"] == "reset_link_created")
    assert created["details"] == {"email": "admin@example.com", "by": "email"}


def test_an_unknown_email_gets_the_same_answer(team, browser, emails):
    known, unknown = (
        forgot(browser(), f"{name}@example.com") for name in ("admin", "nobody")
    )
    assert (known.status_code, known.content) == (unknown.status_code, unknown.content)
    assert len(emails) == 1


def test_an_emailed_link_works_for_one_hour(team, browser, emails, db):
    forgot(browser(), "admin@example.com")
    move_back(db, 60)
    assert set_password(browser(), token_in(link_in(emails[0]))).status_code == 400


def test_nobody_gets_many_emails(team, browser, emails, db):
    for _ in range(3):
        forgot(browser(), "admin@example.com")
    assert len(emails) == 1  # one in five minutes

    for _ in range(7):
        move_back(db, 6)
        assert forgot(browser(), "admin@example.com").status_code == 204
    assert len(emails) == 5  # and five a day
    forgot(browser(), "member@example.com")
    assert len(emails) == 6
    # Only the newest link of a person works.
    assert set_password(browser(), token_in(link_in(emails[3]))).status_code == 400
    assert set_password(browser(), token_in(link_in(emails[4]))).status_code == 204


def test_all_emails_together_have_a_limit(team, browser, emails, monkeypatch):
    monkeypatch.setattr("app.passwords.ALL_EMAILS_A_DAY", 1)
    forgot(browser(), "admin@example.com")
    assert forgot(browser(), "member@example.com").status_code == 204
    assert len(emails) == 1


def test_without_an_email_service_it_says_so(team, browser, db):
    assert browser().get(FORGOT).json() == {"by_email": False}
    assert forgot(browser(), "admin@example.com").status_code == 503
    assert db.scalar(select(PasswordReset)) is None


@pytest.mark.parametrize("problem", [401, httpx.ConnectTimeout("slow")])
def test_a_problem_of_brevo_is_logged_without_private_data(
    team, browser, emails, monkeypatch, caplog, problem
):
    def post(*_, **__):
        if isinstance(problem, Exception):
            raise problem
        return httpx.Response(problem, json={"message": "admin@example.com"})

    monkeypatch.setattr(httpx, "post", post)
    assert forgot(browser(), "admin@example.com").status_code == 204
    assert "An email was not sent" in caplog.text
    assert "admin@example.com" not in caplog.text
    assert "token" not in caplog.text
