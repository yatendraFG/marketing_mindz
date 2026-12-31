import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.main import app
from app.models import (
    AuditLog,
    Company,
    Invitation,
    LoginSession,
    Membership,
    Role,
    User,
)
from app.tenancy import CompanySession
from tests.conftest import PASSWORD, PASSWORD_HASH

NOT_ADMINS = [Role.MARKETING_MANAGER, Role.SOCIAL_MEDIA_MANAGER, Role.VIEWER, None]


@pytest.fixture
def admin(sign_in, two_companies):
    return sign_in(Role.COMPANY_ADMIN, two_companies[0], "admin@example.com")


def invite(client, email="new@example.com", role="viewer"):
    return client.post("/api/team/invitations", json={"email": email, "role": role})


def token_of(response):
    assert response.status_code == 201
    return response.json()["url"].split("#token=")[1]


def accept(client, token, full_name="New Person", password=PASSWORD):
    return client.post(
        "/api/auth/accept-invitation",
        json={"token": token, "full_name": full_name, "password": password},
    )


def show(client, token):
    return client.post("/api/auth/invitation", json={"token": token})


def actions(client):
    return [entry["action"] for entry in client.get("/api/audit-log").json()]


# Invitations


def test_an_invited_person_joins_with_the_chosen_role(admin, browser, db):
    token = token_of(invite(admin, "New@Example.com", "social_media_manager"))
    assert db.scalar(select(Invitation.token_hash)) != token
    assert [i["email"] for i in admin.get("/api/team/invitations").json()] == [
        "new@example.com"
    ]

    visitor = browser()
    assert show(visitor, token).json() == {
        "company_name": "First",
        "email": "new@example.com",
        "role": "social_media_manager",
        "has_account": False,
    }
    assert accept(visitor, token).status_code == 201
    me = visitor.get("/api/auth/me").json()
    assert (me["company"]["name"], me["role"]) == ("First", "social_media_manager")
    assert admin.get("/api/team/invitations").json() == []
    assert len(admin.get("/api/team").json()) == 2
    assert {"member_invited", "invitation_accepted"} <= set(actions(admin))


def test_an_invitation_works_only_once(admin, browser):
    token = token_of(invite(admin))
    accept(browser(), token)
    assert show(browser(), token).status_code == 400
    assert accept(browser(), token).status_code == 400
    assert accept(browser(), "made-up").status_code == 400


def test_replaced_cancelled_and_expired_invitations_stop_working(admin, browser, db):
    replaced = token_of(invite(admin))
    cancelled = token_of(invite(admin))
    assert show(browser(), replaced).status_code == 400

    [listed] = admin.get("/api/team/invitations").json()
    url = f"/api/team/invitations/{listed['id']}"
    assert admin.delete(url).status_code == 204
    assert admin.delete(url).status_code == 404
    assert accept(browser(), cancelled).status_code == 400

    expired = token_of(invite(admin))
    db.execute(
        text("UPDATE invitations SET expires_at = expires_at - INTERVAL 48 HOUR")
    )
    db.commit()
    assert accept(browser(), expired).status_code == 400
    assert admin.get("/api/team/invitations").json() == []


def test_invitations_to_a_suspended_company_stop_working(admin, browser, db):
    token = token_of(invite(admin))
    db.execute(text("UPDATE companies SET status = 'suspended'"))
    db.commit()
    assert accept(browser(), token).status_code == 400


def test_invalid_invitations_are_refused(admin, browser):
    assert invite(admin, "admin@example.com").status_code == 409
    assert invite(admin, role="super_admin").status_code == 422
    token = token_of(invite(admin))
    assert accept(browser(), token, full_name=None).status_code == 422
    assert accept(browser(), token, password="short").status_code == 422


def test_accounts_in_use_elsewhere_cannot_be_taken_over(
    admin, sign_in, browser, two_companies
):
    sign_in(Role.VIEWER, two_companies[1], "other@example.com")
    sign_in(email="platform@example.com")  # Super Admin
    for email in ("other@example.com", "platform@example.com"):
        token = token_of(invite(admin, email))
        visitor = browser()
        assert show(visitor, token).json()["has_account"] is True
        wrong = accept(visitor, token, password="not-the-password")
        assert wrong.status_code == 400
        assert accept(visitor, token).status_code == 409
        assert visitor.get("/api/auth/me").status_code == 401
    assert len(admin.get("/api/team").json()) == 1


def test_a_former_member_can_return_with_their_old_password(
    admin, sign_in, browser, two_companies
):
    member = sign_in(Role.VIEWER, two_companies[0], "back@example.com")
    admin.delete(f"/api/team/{member.user_id}")
    token = token_of(invite(admin, "back@example.com", "marketing_manager"))

    visitor = browser()
    assert accept(visitor, token, password="not-the-password").status_code == 400
    assert accept(visitor, token, full_name=None).status_code == 201
    assert visitor.get("/api/auth/me").json()["role"] == "marketing_manager"


# Members


def test_role_changes_and_removal(admin, sign_in, two_companies, browser):
    member = sign_in(Role.VIEWER, two_companies[0], "member@example.com")
    url = f"/api/team/{member.user_id}"

    changed = admin.patch(url, json={"role": "marketing_manager"})
    assert changed.json()["role"] == "marketing_manager"
    assert member.get("/api/auth/me").json()["role"] == "marketing_manager"

    assert admin.delete(url).status_code == 204
    assert member.get("/api/auth/me").status_code == 401
    login = {"email": "member@example.com", "password": PASSWORD}
    assert browser().post("/api/auth/login", json=login).status_code == 403
    assert admin.delete(url).status_code == 404
    entries = admin.get("/api/audit-log").json()
    assert entries[0]["action"] == "member_removed"
    assert entries[1]["details"] == {
        "email": "member@example.com",
        "from": "viewer",
        "to": "marketing_manager",
    }


def test_the_only_company_admin_cannot_leave_or_step_down(
    admin, sign_in, two_companies
):
    url = f"/api/team/{admin.user_id}"
    assert admin.delete(url).status_code == 409
    assert admin.patch(url, json={"role": "viewer"}).status_code == 409
    assert admin.patch(url, json={"role": "company_admin"}).status_code == 200

    sign_in(Role.COMPANY_ADMIN, two_companies[0])
    assert admin.patch(url, json={"role": "viewer"}).status_code == 200
    assert admin.get("/api/team").status_code == 403


def test_other_companies_are_out_of_reach(admin, sign_in, two_companies):
    outsider = sign_in(Role.COMPANY_ADMIN, two_companies[1], "outsider@example.com")
    member = sign_in(Role.VIEWER, two_companies[0])
    invite(admin)
    [invitation] = admin.get("/api/team/invitations").json()

    assert [m["email"] for m in outsider.get("/api/team").json()] == [
        "outsider@example.com"
    ]
    assert outsider.get("/api/team/invitations").json() == []
    url = f"/api/team/{member.user_id}"
    assert outsider.patch(url, json={"role": "viewer"}).status_code == 404
    assert outsider.delete(url).status_code == 404
    cancel = outsider.delete(f"/api/team/invitations/{invitation['id']}")
    assert cancel.status_code == 404


@pytest.mark.parametrize("role", NOT_ADMINS)
def test_only_a_company_admin_manages_the_team(admin, sign_in, two_companies, role):
    client = sign_in(role, two_companies[0])
    url = f"/api/team/{admin.user_id}"
    responses = [
        client.get("/api/team"),
        client.get("/api/team/invitations"),
        invite(client),
        client.delete("/api/team/invitations/1"),
        client.patch(url, json={"role": "viewer"}),
        client.delete(url),
    ]
    assert {response.status_code for response in responses} == {403}


def test_two_admins_removing_each_other_leave_one_admin(test_engine):
    """Uses real separate connections, so it cleans up after itself."""
    tables = (AuditLog, LoginSession, Membership, User, Company)

    def separate_sessions():
        with CompanySession(test_engine, expire_on_commit=False) as session:
            yield session

    with Session(test_engine) as db:
        company = Company(name="Race")
        users = [
            User(email=f"r{n}@example.com", full_name="R", password_hash=PASSWORD_HASH)
            for n in range(2)
        ]
        db.add_all([company, *users])
        db.flush()
        db.add_all(
            Membership(company_id=company.id, user_id=u.id, role=Role.COMPANY_ADMIN)
            for u in users
        )
        db.commit()
        ids = [user.id for user in users]

    app.dependency_overrides[get_db] = separate_sessions
    try:
        clients = [TestClient(app), TestClient(app)]
        for n, client in enumerate(clients):
            login = {"email": f"r{n}@example.com", "password": PASSWORD}
            assert client.post("/api/auth/login", json=login).status_code == 200
        start = threading.Barrier(2)

        def demote_other(n):
            start.wait()
            url = f"/api/team/{ids[1 - n]}"
            return clients[n].patch(url, json={"role": "viewer"}).status_code

        with ThreadPoolExecutor(2) as pool:
            codes = sorted(pool.map(demote_other, range(2)))
        with Session(test_engine) as db:
            roles = db.scalars(select(Membership.role)).all()
    finally:
        app.dependency_overrides.clear()
        with Session(test_engine) as db:
            for table in tables:
                db.execute(delete(table))
            db.commit()
    assert codes == [200, 403]
    assert sorted(roles) == [Role.COMPANY_ADMIN, Role.VIEWER]


# Own password


def test_changing_your_own_password(admin, browser):
    url = "/api/auth/change-password"
    credentials = {"email": "admin@example.com", "password": PASSWORD}
    second_browser = browser()
    second_browser.post("/api/auth/login", json=credentials)

    data = {"current_password": "wrong-password", "new_password": "another-password"}
    assert admin.post(url, json=data).status_code == 400
    data["current_password"] = PASSWORD
    assert admin.post(url, json=data | {"new_password": "short"}).status_code == 422
    assert admin.post(url, json=data).status_code == 204

    assert admin.get("/api/auth/me").status_code == 200
    assert second_browser.get("/api/auth/me").status_code == 401
    assert browser().post("/api/auth/login", json=credentials).status_code == 401
    assert "password_changed" in actions(admin)
