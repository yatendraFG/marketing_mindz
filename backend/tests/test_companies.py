import pytest
from sqlalchemy import select

import manage
from app.models import AuditLog, Role, User
from tests.conftest import PASSWORD


def test_super_admin_suspends_and_reopens_a_company(sign_in, two_companies, db):
    boss = sign_in()
    member = sign_in(Role.COMPANY_ADMIN, two_companies[0])
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    url = f"/api/companies/{two_companies[0].id}"

    listed = boss.get("/api/companies").json()
    assert [company["name"] for company in listed] == ["First", "Second"]
    assert set(listed[0]) == {"id", "name", "status", "created_at"}

    assert boss.patch(url, json={"status": "suspended"}).json()["status"] == "suspended"
    assert member.get("/api/auth/me").status_code == 403
    assert other.get("/api/auth/me").status_code == 200

    assert boss.patch(url, json={"status": "active"}).status_code == 200
    assert member.get("/api/auth/me").status_code == 200

    entries = db.scalars(
        select(AuditLog).where(AuditLog.action == "company_status_changed")
    ).all()
    assert [entry.details["status"] for entry in entries] == ["suspended", "active"]
    assert boss.patch("/api/companies/0", json={"status": "active"}).status_code == 404
    assert boss.patch(url, json={"status": "deleted"}).status_code == 422


@pytest.mark.parametrize("role", list(Role))
def test_company_users_cannot_manage_companies(sign_in, two_companies, role):
    client = sign_in(role, two_companies[0])
    url = f"/api/companies/{two_companies[1].id}"
    assert client.get("/api/companies").status_code == 403
    assert client.patch(url, json={"status": "suspended"}).status_code == 403


def test_super_admin_is_created_only_by_the_command(new_app_session, browser, db):
    with new_app_session() as session:
        manage.create_super_admin(session, " Boss@Example.com ", " The Boss ", PASSWORD)

    client = browser()
    login = {"email": "boss@example.com", "password": PASSWORD}
    account = client.post("/api/auth/login", json=login).json()
    assert account["user"]["is_super_admin"] is True
    assert account["company"] is None
    assert client.get("/api/companies").status_code == 200

    # Extra fields sent to the website are ignored.
    browser().post(
        "/api/auth/register",
        json={
            "company_name": "Sneaky",
            "full_name": "Sneaky",
            "email": "sneaky@example.com",
            "password": PASSWORD,
            "is_super_admin": True,
        },
    )
    sneaky = db.scalar(select(User).where(User.email == "sneaky@example.com"))
    assert sneaky.is_super_admin is False


@pytest.mark.parametrize(
    ("email", "name", "password"),
    [
        ("not-an-email", "Boss", PASSWORD),
        ("boss@example.com", " ", PASSWORD),
        ("boss@example.com", "Boss", "short"),
        ("taken@example.com", "Boss", PASSWORD),
    ],
)
def test_the_command_refuses_bad_input(new_app_session, db, email, name, password):
    db.add(User(email="taken@example.com", full_name="T", password_hash="x"))
    db.commit()
    with new_app_session() as session, pytest.raises(SystemExit, match="Not created"):
        manage.create_super_admin(session, email, name, password)
    assert db.scalar(select(User).where(User.is_super_admin)) is None
