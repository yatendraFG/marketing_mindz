import pytest
from sqlalchemy import select, text

import manage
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
