"""The topic API: planning, reading, adding, editing, reviewing and history."""

from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select, update

from app import planning
from app.models import (
    AuditLog,
    Product,
    ResearchStatus,
    Role,
    Strategy,
    StrategyStatus,
    Topic,
    TopicPlan,
    TopicStatus,
)
from tests.test_research import SUGGESTED, fill_profile

URL = "/api/topics"
TODAY = date(2027, 1, 15)
JANUARY, FEBRUARY = "2027-01-01", "2027-02-01"
MONTH = {"start": FEBRUARY, "end": "2027-02-28"}
S = TopicStatus


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    monkeypatch.setattr(planning, "company_today", lambda db: TODAY)


def approve_strategy(db, company, user_id, title="Plan"):
    db.execute(
        update(Strategy)
        .where(Strategy.company_id == company.id)
        .values(status=StrategyStatus.REPLACED)
    )
    strategy = Strategy(
        company_id=company.id,
        months=3,
        status=StrategyStatus.APPROVED,
        title=title,
        is_sample=True,
        requested_by_id=user_id,
    )
    db.add(strategy)
    db.commit()
    return strategy.id


@pytest.fixture
def editor(sign_in, two_companies, db):
    """The Social Media Manager may do everything with topics."""
    fill_profile(db, two_companies[0])
    client = sign_in(Role.SOCIAL_MEDIA_MANAGER, two_companies[0])
    client.strategy_id = approve_strategy(db, two_companies[0], client.user_id)
    return client


@pytest.fixture
def written(editor, two_companies, db):
    """Returns a function that saves what the AI would write, and returns it."""
    plan = TopicPlan(
        company_id=two_companies[0].id,
        month=date(2027, 2, 1),
        per_week=2,
        strategy_id=editor.strategy_id,
        status=ResearchStatus.READY,
        requested_by_id=editor.user_id,
    )
    db.add(plan)
    db.commit()
    plan_id = plan.id

    def create(status=S.IN_REVIEW, day=2, **values):
        values = {"title": f"Topic {day}", "planned_on": date(2027, 2, day)} | values
        topic = Topic(
            company_id=two_companies[0].id,
            plan_id=plan_id,
            strategy_id=editor.strategy_id,
            kind="event",
            text="Text",
            reasoning="Reason",
            evidence=[{"kind": "strategy", "label": "Campaign"}],
            is_sample=True,
            status=status,
            **values,
        )
        db.add(topic)
        db.commit()
        return editor.get(f"{URL}/{topic.id}").json()

    return create


NEW = {
    "planned_on": "2027-02-10",
    "kind": "product",
    "title": "New bread",
    "text": "Show it",
    "reasoning": "People ask for it",
}


def edit(client, topic, **changes):
    fields = ("version", "planned_on", "kind", "title", "text", "reasoning")
    body = {name: topic[name] for name in fields} | changes
    return client.put(f"{URL}/{topic['id']}", json=body)


def act(client, topics, action, comment=None):
    chosen = [{"id": topic["id"], "version": topic["version"]} for topic in topics]
    body = {"topics": chosen, "action": action, "comment": comment}
    return client.post(f"{URL}/decision", json=body)


def rewrite(client, topic):
    return client.post(
        f"{URL}/{topic['id']}/rewrite", json={"version": topic["version"]}
    )


# Planning a month


def test_asking_for_topics(editor, db):
    body = {"month": FEBRUARY, "per_week": 3}
    response = editor.post(f"{URL}/plans", json=body)
    assert response.status_code == 202
    plan = response.json()
    assert (plan["month"], plan["per_week"], plan["status"]) == (FEBRUARY, 3, "waiting")
    # A second click does not start it twice, but anything else has to wait.
    assert editor.post(f"{URL}/plans", json=body).json() == plan
    for other in ({"per_week": 2}, {"month": JANUARY}):
        assert editor.post(f"{URL}/plans", json=body | other).status_code == 409
    assert editor.get(f"{URL}/plans").json() == [plan]
    log = db.scalars(
        select(AuditLog.details).where(AuditLog.action == "topics_requested")
    ).all()
    assert log == [{"month": "2027-02", "per_week": 3}]


@pytest.mark.parametrize(
    "change",
    [
        {"per_week": 4},
        {"per_week": None},
        {"month": "2027-02-02"},
        {"month": "2027-03-01"},
        {"month": "2026-12-01"},
        {"month": "February"},
    ],
)
def test_only_agreed_plans(editor, change):
    body = {"month": FEBRUARY, "per_week": 3} | change
    assert editor.post(f"{URL}/plans", json=body).status_code == 422
    assert editor.get(f"{URL}/plans").json() == []


def test_the_choices_for_planning(editor, monkeypatch):
    assert editor.get(f"{URL}/planning").json() == {
        "today": "2027-01-15",
        "months": [JANUARY, FEBRUARY],
        "strategy_id": editor.strategy_id,
        "strategy_title": "Plan",
    }
    # On the last day, nothing is left of this month.
    monkeypatch.setattr(planning, "company_today", lambda db: date(2027, 1, 31))
    assert editor.get(f"{URL}/planning").json()["months"] == [FEBRUARY]
    body = {"month": JANUARY, "per_week": 3}
    assert editor.post(f"{URL}/plans", json=body).status_code == 422


def test_it_needs_an_approved_strategy_and_a_profile(editor, db):
    body = {"month": FEBRUARY, "per_week": 3}
    db.execute(update(Strategy).values(status=StrategyStatus.IN_REVIEW))
    db.commit()
    for path, data in ((f"{URL}/plans", body), (URL, NEW)):
        response = editor.post(path, json=data)
        assert response.status_code == 409
        assert "Approve a strategy first" in response.json()["detail"]
    assert editor.get(f"{URL}/planning").json()["strategy_id"] is None
    db.execute(delete(Product))
    db.commit()
    response = editor.post(f"{URL}/plans", json=body)
    assert response.json()["detail"].endswith("Still missing: products.")


def test_a_month_is_only_filled_up(editor, written, db):
    for day in (2, 3, 9, 10, 16, 17, 23):
        written(day=day)
    last = written(day=24)
    body = {"month": FEBRUARY, "per_week": 2}
    response = editor.post(f"{URL}/plans", json=body)
    assert response.status_code == 409
    assert "already has enough topics" in response.json()["detail"]
    act(editor, [last], "rejected")
    assert editor.post(f"{URL}/plans", json=body).status_code == 202


# Reading


def test_topics_by_date(editor, written, db, two_companies):
    second, first = written(day=9), written(day=1)
    written(day=1, planned_on=date(2027, 3, 1))
    found = editor.get(URL, params=MONTH).json()
    assert [topic["id"] for topic in found] == [first["id"], second["id"]]
    assert all(topic["from_current_strategy"] for topic in found)
    week = {"start": "2027-02-08", "end": "2027-02-14"}
    assert [t["id"] for t in editor.get(URL, params=week).json()] == [second["id"]]
    for wrong in (
        {},
        {"start": FEBRUARY},
        {"start": FEBRUARY, "end": JANUARY},
        {"start": JANUARY, "end": "2027-12-31"},
    ):
        assert editor.get(URL, params=wrong).status_code == 422
    # A newer strategy: the topics stay, and say that they are from an older one.
    approve_strategy(db, two_companies[0], editor.user_id, "Newer")
    found = editor.get(URL, params=MONTH).json()
    assert [topic["from_current_strategy"] for topic in found] == [False, False]


# Adding and editing


def test_adding_a_topic(editor, db):
    response = editor.post(URL, json=NEW | {"is_sample": True, "status": "approved"})
    assert response.status_code == 201
    topic = response.json()
    assert {name: topic[name] for name in NEW} == NEW
    # Not a sample, but it needs approval like all others.
    assert (topic["status"], topic["is_sample"]) == ("in_review", False)
    assert topic["added_by"] and topic["evidence"] == []
    assert editor.get(URL, params=MONTH).json()[0]["id"] == topic["id"]
    assert "topic_added" in db.scalars(select(AuditLog.action)).all()


@pytest.mark.parametrize(
    "change",
    [
        {"planned_on": "2027-01-14"},
        {"planned_on": "2029-01-01"},
        {"kind": "other"},
        {"title": " "},
        {"text": "x" * 5001},
        {"reasoning": ""},
    ],
)
def test_wrong_topics(editor, written, change):
    assert editor.post(URL, json=NEW | change).status_code == 422
    topic = written()
    assert edit(editor, topic, **change).status_code == 422
    assert editor.get(f"{URL}/{topic['id']}").json() == topic


def test_editing(editor, written, db):
    topic = written(S.APPROVED)
    assert edit(editor, topic).json() == topic  # nothing changed: still approved
    changed = edit(editor, topic, title="  Better ", planned_on="2027-02-20").json()
    assert (changed["title"], changed["planned_on"]) == ("Better", "2027-02-20")
    assert changed["status"] == "in_review"
    assert changed["evidence"] == topic["evidence"]
    assert edit(editor, topic, title="Too late").status_code == 409
    # The day of an old topic may stay, but not move to another day in the past.
    old = written(planned_on=TODAY - timedelta(days=5))
    assert edit(editor, old, title="Fixed").status_code == 200
    log = db.scalars(
        select(AuditLog.details)
        .where(AuditLog.action == "topic_edited")
        .order_by(AuditLog.id)
    ).all()
    assert log == [{"name": "Better"}, {"name": "Fixed"}]


# Reviewing


def test_from_a_request_for_changes_to_approval(editor, written):
    topic = written()
    refused = act(editor, [topic], "revision_requested", " ")
    assert refused.status_code == 422
    [topic] = act(editor, [topic], "revision_requested", "Add prices").json()
    assert topic["status"] == "revision_requested"
    assert act(editor, [topic], "approved").status_code == 409  # not in review
    topic = edit(editor, topic, text="With prices").json()
    [topic] = act(editor, [topic], "approved", "Good").json()
    assert topic["status"] == "approved"
    reviews = editor.get(f"{URL}/{topic['id']}").json()["reviews"]
    assert [(r["action"], r["comment"]) for r in reviews] == [
        ("revision_requested", "Add prices"),
        ("approved", "Good"),
    ]
    assert all(r["user_name"] and r["created_at"] for r in reviews)


def test_approving_several_topics(editor, written):
    topics = [written(day=day) for day in (1, 2, 3)]
    changed = edit(editor, topics[2], title="Changed").json()
    assert act(editor, topics, "approved").status_code == 409  # one is out of date
    states = {t["status"] for t in editor.get(URL, params=MONTH).json()}
    assert states == {"in_review"}
    for action in ("rejected", "revision_requested"):
        assert act(editor, topics[:2], action, "All").status_code == 422
    assert act(editor, [topics[0], topics[0]], "approved").status_code == 422
    assert act(editor, [], "approved").status_code == 422
    assert act(editor, topics, "submitted").status_code == 422
    done = act(editor, [*topics[:2], changed], "approved").json()
    assert [topic["status"] for topic in done] == ["approved"] * 3


def test_a_rejected_topic_is_closed(editor, written):
    [topic] = act(editor, [written()], "rejected").json()
    assert edit(editor, topic, title="Again").status_code == 409
    assert act(editor, [topic], "approved").status_code == 409
    assert rewrite(editor, topic).status_code == 409


def test_the_ai_writes_a_topic_again(editor, written):
    topic = written()
    assert rewrite(editor, topic).status_code == 409  # nobody asked for changes
    [topic] = act(editor, [topic], "revision_requested", "Shorter").json()
    response = rewrite(editor, topic)
    assert response.status_code == 202
    waiting = response.json()
    assert waiting["status"] == "waiting"
    assert rewrite(editor, topic).status_code == 409
    assert edit(editor, waiting, title="Mine").status_code == 409


# Who may do what


@pytest.mark.parametrize("role", [*Role, None])
def test_roles(sign_in, two_companies, written, role):
    topic, wanted = written(), written(S.REVISION_REQUESTED)
    client = sign_in(role, two_companies[0])
    can_read = 403 if role is None else 200
    for path in ("", "/plans", "/planning", f"/{topic['id']}"):
        params = MONTH if path == "" else None
        assert client.get(f"{URL}{path}", params=params).status_code == can_read
    allowed = role not in (Role.VIEWER, None)
    plan = client.post(f"{URL}/plans", json={"month": FEBRUARY, "per_week": 3})
    assert plan.status_code == (202 if allowed else 403)
    assert client.post(URL, json=NEW).status_code == (201 if allowed else 403)
    assert rewrite(client, wanted).status_code == (202 if allowed else 403)
    assert act(client, [topic], "approved").status_code == (200 if allowed else 403)
    assert edit(client, topic, title="New").status_code == (409 if allowed else 403)


def test_another_company_cannot_reach_it(
    sign_in, two_companies, written, editor, db
):
    topic, wanted = written(), written(S.REVISION_REQUESTED)
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    fill_profile(db, two_companies[1])
    assert other.get(URL, params=MONTH).json() == []
    assert other.get(f"{URL}/plans").json() == []
    assert other.get(f"{URL}/planning").json()["strategy_id"] is None
    assert other.get(f"{URL}/{topic['id']}").status_code == 404
    assert edit(other, topic, title="Mine").status_code == 404
    assert act(other, [topic], "approved").status_code == 404
    assert rewrite(other, wanted).status_code == 404
    # The first company's strategy is not theirs.
    body = {"month": FEBRUARY, "per_week": 3}
    assert other.post(f"{URL}/plans", json=body).status_code == 409
    assert other.post(URL, json=NEW).status_code == 409
    assert editor.get(f"{URL}/{topic['id']}").json() == topic


# For whom, why, where and how


def test_a_topic_by_a_person(editor, db):
    new = NEW | SUGGESTED | {"planned_time": "18:30"}
    topic = editor.post(URL, json=new).json()
    assert SUGGESTED.items() <= topic.items()
    assert topic["planned_time"] == "18:30:00"
    draft = editor.post("/api/quick-posts/draft", json={"topic_id": topic["id"]})
    assert draft.json()["time"] == "18:30"
    emptied = topic | {name: "" for name in (*SUGGESTED, "planned_time")}
    url = f"{URL}/{topic['id']}"
    saved = editor.put(url, json=emptied).json()
    assert all(saved[name] is None for name in (*SUGGESTED, "planned_time"))
    draft = editor.post("/api/quick-posts/draft", json={"topic_id": topic["id"]})
    assert draft.json()["time"] == "10:00"
    assert db.get(Topic, topic["id"]).platform is None
