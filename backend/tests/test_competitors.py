import threading

import pytest
from sqlalchemy import delete, func, select

from app.competitors import MAX_COMPETITORS
from app.models import (
    AuditLog,
    Base,
    Company,
    Competitor,
    FindingCategory,
    Membership,
    ResearchFinding,
    ResearchKind,
    ResearchRun,
    ResearchStatus,
    Role,
    User,
)

URL = "/api/competitors"
NEW = {"name": "Delta Bread", "website": "delta.example", "notes": "Cheaper"}


@pytest.fixture
def editor(sign_in, two_companies):
    return sign_in(Role.MARKETING_MANAGER, two_companies[0])


def test_add_change_and_remove(editor, db):
    assert editor.get(URL).json() == []
    response = editor.post(URL, json=NEW)
    assert response.status_code == 201
    first = response.json()
    assert first == NEW | {
        "website": "https://delta.example/",
        "id": first["id"],
        "version": 1,
        "is_confirmed": True,
        "is_sample": False,
    }
    second = editor.post(URL, json={"name": "Epsilon"}).json()
    assert editor.get(URL).json() == [first, second]

    url = f"{URL}/{first['id']}"
    assert editor.put(url, json=first).json() == first  # nothing changed
    changed = editor.put(url, json=first | {"notes": None}).json()
    assert changed == first | {"notes": None, "version": 2}

    # Old versions can neither change nor remove it.
    assert editor.put(url, json=first).status_code == 409
    assert editor.delete(url, params={"version": 1}).status_code == 409
    assert editor.delete(url, params={"version": 2}).status_code == 204
    assert editor.delete(url, params={"version": 2}).status_code == 404
    assert editor.get(URL).json() == [second]

    log = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    assert [(e.action, e.details) for e in log if e.action != "login"] == [
        ("competitors_added", {"name": "Delta Bread"}),
        ("competitors_added", {"name": "Epsilon"}),
        ("competitors_changed", {"name": "Delta Bread"}),
        ("competitors_removed", {"name": "Delta Bread"}),
    ]


def test_the_user_cannot_set_what_only_the_ai_may_set(editor):
    sneaky = NEW | {"is_sample": True, "is_confirmed": False}
    added = editor.post(URL, json=sneaky).json()
    assert (added["is_sample"], added["is_confirmed"]) == (False, True)


def test_the_same_name_twice(editor):
    editor.post(URL, json=NEW)
    other = editor.post(URL, json={"name": "Epsilon"}).json()
    again = editor.post(URL, json={"name": "  DELTA bread "})
    assert again.status_code == 409
    assert "already in the list" in again.json()["detail"]
    renamed = editor.put(f"{URL}/{other['id']}", json=other | {"name": "Delta Bread"})
    assert renamed.status_code == 409
    assert [c["name"] for c in editor.get(URL).json()] == ["Delta Bread", "Epsilon"]


def test_the_limit(editor):
    for number in range(MAX_COMPETITORS):
        assert editor.post(URL, json={"name": f"C{number}"}).status_code == 201
    response = editor.post(URL, json={"name": "One more"})
    assert response.status_code == 409
    assert "up to 10" in response.json()["detail"]


@pytest.mark.parametrize(
    "values",
    [{"name": " "}, {"name": "a" * 201}, {"website": "nonsense"}, {"notes": "a" * 5001}],
)
def test_bad_input_is_refused(editor, values):
    assert editor.post(URL, json=NEW | values).status_code == 422


@pytest.mark.parametrize("role", [*Role, None])
def test_who_may_see_and_change(editor, sign_in, two_companies, role):
    item = editor.post(URL, json=NEW).json()
    url = f"{URL}/{item['id']}"
    client = sign_in(role, two_companies[0])
    allowed = role in {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}
    assert client.get(URL).status_code == (403 if role is None else 200)
    added = client.post(URL, json={"name": "New"})
    assert added.status_code == (201 if allowed else 403)
    assert client.put(url, json=item).status_code == (200 if allowed else 403)
    removed = client.delete(url, params={"version": 1})
    assert removed.status_code == (204 if allowed else 403)


def test_companies_are_separate(editor, sign_in, two_companies):
    item = editor.post(URL, json=NEW).json()
    url = f"{URL}/{item['id']}"
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.get(URL).json() == []
    assert other.put(url, json=item).status_code == 404
    assert other.delete(url, params={"version": 1}).status_code == 404
    assert other.post(URL, json=NEW).status_code == 201  # the same name is fine
    assert editor.get(URL).json() == [item]


def test_research_goes_with_its_competitor(editor, db, two_companies):
    item = editor.post(URL, json=NEW).json()
    company_id = two_companies[0].id
    for competitor_id in (item["id"], None):
        run = ResearchRun(
            company_id=company_id,
            kind=ResearchKind.COMPETITOR if competitor_id else ResearchKind.MARKET,
            competitor_id=competitor_id,
            requested_by_id=editor.user_id,
        )
        db.add(run)
        db.flush()
        db.add(
            ResearchFinding(
                company_id=company_id,
                run_id=run.id,
                position=1,
                category=FindingCategory.NEWS,
                title="T",
                summary="S",
                relevance="R",
            )
        )
        db.commit()
        assert (run.status, run.gaps) == (ResearchStatus.WAITING, [])
    editor.delete(f"{URL}/{item['id']}", params={"version": 1})
    db.commit()
    assert db.scalars(select(ResearchRun.competitor_id)).all() == [None]
    assert db.scalar(select(func.count(ResearchFinding.id))) == 1


def test_two_people_cannot_pass_the_limit_together(test_engine):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.database import get_db
    from app.main import app
    from app.tenancy import CompanySession
    from tests.conftest import PASSWORD, PASSWORD_HASH

    def real_session():
        with CompanySession(test_engine, expire_on_commit=False) as session:
            yield session

    try:
        with Session(test_engine) as db:
            company = Company(name="Busy")
            user = User(email="b@x.example", full_name="B", password_hash=PASSWORD_HASH)
            db.add_all([company, user])
            db.flush()
            db.add(
                Membership(
                    company_id=company.id, user_id=user.id, role=Role.COMPANY_ADMIN
                )
            )
            db.add_all(
                Competitor(company_id=company.id, name=f"C{n}")
                for n in range(MAX_COMPETITORS - 1)
            )
            db.commit()
        app.dependency_overrides[get_db] = real_session
        client = TestClient(app)
        client.post(
            "/api/auth/login", json={"email": "b@x.example", "password": PASSWORD}
        )
        answers = []
        threads = [
            threading.Thread(
                target=lambda n=n: answers.append(
                    client.post(URL, json={"name": f"New {n}"}).status_code
                )
            )
            for n in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(answers) == [201, 409, 409, 409]
    finally:
        app.dependency_overrides.clear()
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))
