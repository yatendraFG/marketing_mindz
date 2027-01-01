"""The strategy API: asking, reading, editing, reviewing and history."""

import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.auth import SESSION_COOKIE
from app.database import get_db
from app.main import app
from app.models import (
    AuditLog,
    Base,
    Company,
    Membership,
    Product,
    ResearchRun,
    Role,
    Strategy,
    StrategyItem,
    StrategyStatus,
    User,
)
from app.tenancy import CompanySession
from tests.conftest import PASSWORD, PASSWORD_HASH
from tests.test_research import SUGGESTED, fill_profile
from tests.test_strategy_flow import SECTIONS, add_research

URL = "/api/strategies"
S = StrategyStatus


@pytest.fixture
def editor(sign_in, two_companies, db):
    company = two_companies[0]
    fill_profile(db, company)
    client = sign_in(Role.MARKETING_MANAGER, company)
    add_research(db, company.id, client.user_id, ["Trend"])
    return client


@pytest.fixture
def written(editor, two_companies, db):
    """Returns a function that saves what the AI would write, and returns it."""

    def create(status=S.DRAFT, **values):
        strategy = Strategy(
            company_id=two_companies[0].id,
            status=status,
            months=3,
            title="Plan",
            summary="Summary",
            is_sample=True,
            requested_by_id=editor.user_id,
            **values,
        )
        db.add(strategy)
        db.flush()
        db.add_all(
            StrategyItem(
                company_id=two_companies[0].id,
                strategy_id=strategy.id,
                position=position,
                section=section,
                title=f"Item {position}",
                text="Text",
                reasoning="Reason",
                evidence=[{"kind": "profile", "label": "about"}],
            )
            for position, section in enumerate(SECTIONS, 1)
        )
        db.commit()
        return editor.get(f"{URL}/{strategy.id}").json()

    return create


def edit(client, strategy, **changes):
    fields = ("version", "title", "summary", "items")
    body = {name: strategy[name] for name in fields} | changes
    return client.put(f"{URL}/{strategy['id']}", json=body)


def act(client, strategy, action, comment=None, expected=200):
    body = {"version": strategy["version"], "comment": comment}
    path = "submit" if action == "submitted" else "decision"
    if path == "decision":
        body["action"] = action
    response = client.post(f"{URL}/{strategy['id']}/{path}", json=body)
    assert response.status_code == expected, response.json()
    return response.json()


def new_version(client, strategy):
    return client.post(
        f"{URL}/{strategy['id']}/new-version", json={"version": strategy["version"]}
    )


# Asking


def test_asking_for_a_strategy(editor, db):
    assert editor.get(URL).json() == []
    response = editor.post(URL, json={"months": 3})
    assert response.status_code == 202
    strategy = response.json()
    assert (strategy["status"], strategy["months"]) == ("waiting", 3)
    assert strategy["title"] is None and strategy["requested_by"]
    # A second click does not start it twice, but another length has to wait.
    assert editor.post(URL, json={"months": 3}).json() == strategy
    assert editor.post(URL, json={"months": 6}).status_code == 409
    details = editor.get(f"{URL}/{strategy['id']}").json()
    assert (details["items"], details["reviews"]) == ([], [])
    # Nobody can edit or decide while the AI works.
    body = {"title": "T", "summary": "S", "items": [item()]}
    assert edit(editor, details, **body).status_code == 409
    act(editor, strategy, "submitted", expected=409)
    log = db.scalars(
        select(AuditLog.details).where(AuditLog.action == "strategy_requested")
    ).all()
    assert log == [{"months": 3}]


@pytest.mark.parametrize("body", [{}, {"months": 2}, {"months": "3"}, {"months": None}])
def test_only_the_agreed_lengths(editor, body):
    assert editor.post(URL, json=body).status_code == 422


def test_it_needs_a_profile_and_market_research(editor, db):
    db.execute(update(ResearchRun).values(status="failed"))
    db.commit()
    response = editor.post(URL, json={"months": 1})
    assert response.status_code == 409
    assert "market research first" in response.json()["detail"]
    db.execute(delete(Product))
    db.commit()
    response = editor.post(URL, json={"months": 1})
    assert response.json()["detail"].endswith("Still missing: products.")
    assert editor.get(URL).json() == []


def test_the_list_is_newest_first_and_in_parts(editor, written):
    ids = [written()["id"] for _ in range(3)][::-1]
    first = editor.get(URL, params={"limit": 2}).json()
    rest = editor.get(URL, params={"before_id": first[-1]["id"]}).json()
    assert [row["id"] for row in first + rest] == ids


# Editing


def item(**values):
    return {
        "section": "growth",
        "title": "New",
        "text": "Text",
        "reasoning": "Reason",
    } | values


def test_editing(editor, written, db):
    old = written()
    second, first = old["items"][1], old["items"][0]
    forged = [{"kind": "document", "label": "Invented"}]
    items = [
        second | {"text": "  Better  ", "evidence": forged},
        first,
        item(evidence=forged),
    ]
    response = edit(editor, old, title="New plan", items=items)
    assert response.status_code == 200
    new = response.json()
    assert (new["id"], new["title"], new["status"]) == (old["id"], "New plan", "draft")
    assert new["version"] == old["version"] + 1
    assert [(i["title"], i["text"]) for i in new["items"]] == [
        ("Item 2", "Better"),
        ("Item 1", "Text"),
        ("New", "Text"),
    ]
    # Evidence belongs to the item, and nobody can invent it.
    known = [{"kind": "profile", "label": "about"}]
    assert [i["evidence"] for i in new["items"]] == [known, known, []]
    assert editor.get(f"{URL}/{old['id']}").json() == new
    assert edit(editor, old, title="Too late").status_code == 409
    log = db.scalars(
        select(AuditLog.details).where(AuditLog.action == "strategy_edited")
    ).all()
    assert log == [{"name": "New plan"}]


def test_saving_without_a_change_does_nothing(editor, written, db):
    for status in (S.IN_REVIEW, S.APPROVED):
        strategy = written(status)
        assert edit(editor, strategy).json() == strategy
    assert len(editor.get(URL).json()) == 2
    assert "strategy_edited" not in db.scalars(select(AuditLog.action)).all()


def test_wrong_edits(editor, written):
    strategy, other = written(), written()
    first = strategy["items"][0]
    for items in (
        [],
        [first, first],
        [other["items"][0]],
        [item(section="other")],
        [item(title=" ")],
        [item(text="x" * 5001)],
        [item()] * 61,
    ):
        assert edit(editor, strategy, items=items).status_code == 422, items
    assert edit(editor, strategy, summary="").status_code == 422
    assert editor.get(f"{URL}/{strategy['id']}").json() == strategy


def test_editing_an_approved_strategy(editor, written):
    old = written(S.APPROVED)
    copy = edit(editor, old, title="Changed").json()
    assert copy["id"] != old["id"] and copy["based_on_id"] == old["id"]
    assert (copy["status"], copy["title"]) == ("draft", "Changed")
    assert len(copy["items"]) == 6 and all(i["evidence"] for i in copy["items"])
    assert editor.get(f"{URL}/{old['id']}").json() == old
    copy = act(editor, act(editor, copy, "submitted"), "approved")
    assert copy["status"] == "approved"
    assert editor.get(f"{URL}/{old['id']}").json()["status"] == "replaced"


# Reviewing


def test_from_draft_to_approval(editor, written):
    strategy = act(editor, written(), "submitted", "Please look")
    assert strategy["status"] == "in_review"
    act(editor, strategy, "revision_requested", " ", expected=422)
    strategy = act(editor, strategy, "revision_requested", "Add prices")
    strategy = edit(editor, strategy, summary="With prices").json()
    assert strategy["status"] == "revision_requested"
    old_screen = strategy
    strategy = act(editor, strategy, "submitted")
    act(editor, old_screen, "approved", expected=409)
    strategy = act(editor, strategy, "approved")
    assert strategy["status"] == "approved"
    history = [(r["action"], r["comment"]) for r in strategy["reviews"]]
    assert history == [
        ("submitted", "Please look"),
        ("revision_requested", "Add prices"),
        ("submitted", None),
        ("approved", None),
    ]
    assert all(r["user_name"] and r["created_at"] for r in strategy["reviews"])


def test_a_draft_cannot_be_approved_directly(editor, written):
    act(editor, written(), "approved", expected=409)
    act(editor, written(S.IN_REVIEW), "submitted", expected=409)


def test_a_rejected_strategy_is_closed(editor, written):
    strategy = act(editor, written(S.IN_REVIEW), "rejected", "No")
    assert edit(editor, strategy, title="Again").status_code == 409
    act(editor, strategy, "submitted", expected=409)
    assert new_version(editor, strategy).status_code == 409


def test_unknown_decisions_are_refused(editor, written):
    strategy = written(S.IN_REVIEW)
    for action in ("submitted", "replaced", ""):
        body = {"version": strategy["version"], "action": action}
        url = f"{URL}/{strategy['id']}/decision"
        assert editor.post(url, json=body).status_code == 422
    act(editor, strategy, "rejected", "x" * 2001, expected=422)


# A new version by the AI


def test_the_ai_writes_a_new_version(editor, written, db):
    draft = written()
    assert new_version(editor, draft).status_code == 409  # nobody asked for changes
    old = written(S.REVISION_REQUESTED)
    response = new_version(editor, old)
    assert response.status_code == 202
    new = response.json()
    assert (new["status"], new["based_on_id"], new["months"]) == (
        "waiting",
        old["id"],
        3,
    )
    # The old one waits for the AI, and nothing else can start.
    for response in (
        new_version(editor, old),
        edit(editor, old, title="Other"),
        editor.post(URL, json={"months": 3}),
    ):
        assert response.status_code == 409
    act(editor, old, "submitted", expected=409)
    # When it did not work, people can go on with the old one.
    db.execute(update(Strategy).where(Strategy.id == new["id"]).values(status="failed"))
    db.commit()
    assert edit(editor, old, title="Other").status_code == 200


# Who may do what


@pytest.mark.parametrize("role", [*Role, None])
def test_roles(sign_in, two_companies, written, role):
    draft, review, changes = (
        written(),
        written(S.IN_REVIEW),
        written(S.REVISION_REQUESTED),
    )
    client = sign_in(role, two_companies[0])
    can_read = 403 if role is None else 200
    assert client.get(URL).status_code == can_read
    assert client.get(f"{URL}/{draft['id']}").status_code == can_read
    allowed = role in {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}
    expected = 200 if allowed else 403
    draft_edit = edit(client, draft, title="Changed")
    assert draft_edit.status_code == expected
    act(client, draft_edit.json() if allowed else draft, "submitted", None, expected)
    act(client, review, "approved", None, expected)
    started = 202 if allowed else 403
    assert new_version(client, changes).status_code == started
    # The new version is still waiting, so managers get another answer here.
    code = client.post(URL, json={"months": 1}).status_code
    assert code == (409 if allowed else 403)


def test_another_company_cannot_reach_it(sign_in, two_companies, written, editor):
    strategy = written(S.IN_REVIEW)
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.get(URL).json() == []
    assert other.get(f"{URL}/{strategy['id']}").status_code == 404
    assert edit(other, strategy, title="Mine").status_code == 404
    act(other, strategy, "approved", expected=404)
    act(other, strategy, "submitted", expected=404)
    assert new_version(other, strategy).status_code == 404
    assert other.post(URL, json={"months": 1}).status_code == 409  # their own profile
    assert editor.get(f"{URL}/{strategy['id']}").json() == strategy


def test_two_clicks_at_the_same_moment(test_engine):
    """Uses real connections: only one strategy is started."""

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
            fill_profile(db, company)
            add_research(db, company.id, user.id, ["Trend"])
        app.dependency_overrides[get_db] = real_session
        client = TestClient(app)
        login = {"email": "b@x.example", "password": PASSWORD}
        assert client.post("/api/auth/login", json=login).status_code == 200
        assert client.cookies.get(SESSION_COOKIE)
        answers = []

        def click():
            response = client.post(URL, json={"months": 1})
            answers.append((response.status_code, response.json()["id"]))

        threads = [threading.Thread(target=click) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert len(answers) == 4 and len(set(answers)) == 1
        assert answers[0][0] == 202
    finally:
        app.dependency_overrides.clear()
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


# For whom, why, where and how


def test_people_change_it(editor, written):
    old = written(StrategyStatus.APPROVED)
    first, second, *rest = old["items"]
    assert first["top_rank"] is None and first["audience"] is None
    first |= SUGGESTED | {"top_rank": "2", "period": " May "}
    second |= {"platform": "", "top_rank": ""}
    new = edit(editor, old, items=[first, second, *rest]).json()
    assert new["id"] != old["id"]  # a copy of the approved one
    assert SUGGESTED.items() <= new["items"][0].items()
    assert (new["items"][0]["top_rank"], new["items"][0]["period"]) == (2, "May")
    assert new["items"][1]["platform"] is None

@pytest.mark.parametrize("wrong", [{"top_rank": 6}, {"platform": "myspace"}])
def test_what_is_refused(editor, written, wrong):
    old = written()
    items = [old["items"][0] | wrong, *old["items"][1:]]
    assert edit(editor, old, items=items).status_code == 422

def test_one_item_for_each_place(editor, written):
    old = written()
    items = [item | {"top_rank": 1} for item in old["items"]]
    response = edit(editor, old, items=items)
    assert response.status_code == 422 and "same place" in response.text
