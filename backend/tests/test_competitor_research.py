"""Suggested competitors, their websites, and the research about them."""

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

import worker
from app import ai, research_flow, research_tasks
from app.competitors import MAX_COMPETITORS
from app.config import settings
from app.models import (
    AuditLog,
    Base,
    BusinessProfile,
    Company,
    Competitor,
    CompetitorSection,
    DocumentSection,
    ResearchFinding,
    ResearchKind,
    ResearchRun,
    ResearchStatus,
    Role,
    User,
)
from tests.test_research import fill_profile, finding

LIST = "/api/competitors"
RESEARCH = "/api/research/competitors"
SUGGEST = "/api/research/suggestions"
SITE = "https://delta.example/"


# The API


@pytest.fixture
def editor(sign_in, two_companies, db):
    fill_profile(db, two_companies[0])
    return sign_in(Role.MARKETING_MANAGER, two_companies[0])


@pytest.fixture
def delta(editor):
    return editor.post(LIST, json={"name": "Delta", "website": SITE}).json()


def suggested(db, company, **values):
    row = Competitor(
        company_id=company.id, name="Maybe", is_confirmed=False, **values
    )
    db.add(row)
    db.commit()
    return row.id


def add_text(db, company, competitor_id, count=1):
    db.add_all(
        CompetitorSection(
            company_id=company.id,
            competitor_id=competitor_id,
            position=position,
            location=SITE,
            text=f"Text {position}",
        )
        for position in range(1, count + 1)
    )
    db.commit()


def test_research_is_kept_per_competitor(editor, delta, db):
    other = editor.post(LIST, json={"name": "Epsilon"}).json()
    url, other_url = (f"{RESEARCH}/{item['id']}" for item in (delta, other))
    response = editor.post(url)
    assert response.status_code == 202
    assert editor.post(url).json() == response.json()  # a second click
    second = editor.post(other_url).json()  # but another one can start
    assert second["id"] != response.json()["id"]
    assert editor.get(url).json() == [response.json()]
    assert editor.get(other_url).json() == [second]
    assert editor.get("/api/research/market").json() == []
    log = db.scalars(
        select(AuditLog.details).where(
            AuditLog.action == "competitor_research_requested"
        )
    ).all()
    assert log == [{"name": "Delta"}, {"name": "Epsilon"}]
    assert editor.post(f"{RESEARCH}/{other['id'] + 99}").status_code == 404


def test_a_suggestion_must_be_confirmed_first(editor, db, two_companies):
    item_id = suggested(db, two_companies[0])
    assert editor.post(f"{RESEARCH}/{item_id}").status_code == 409
    url = f"{LIST}/{item_id}/confirm"
    assert editor.post(url, json={"version": 7}).status_code == 409
    confirmed = editor.post(url, json={"version": 1}).json()
    assert (confirmed["is_confirmed"], confirmed["version"]) == (True, 2)
    assert editor.post(url, json={"version": 2}).json() == confirmed
    assert editor.post(f"{RESEARCH}/{item_id}").status_code == 202
    actions = db.scalars(select(AuditLog.action)).all()
    assert actions.count("competitors_confirmed") == 1


def test_a_sample_cannot_be_turned_into_a_real_company(editor, db, two_companies):
    item_id = suggested(db, two_companies[0], is_sample=True)
    changed = editor.put(f"{LIST}/{item_id}", json={"name": "Real", "version": 1})
    assert changed.status_code == 409
    assert "sample" in changed.json()["detail"]


def test_asking_for_suggestions(editor, db):
    run = editor.post(SUGGEST).json()
    assert run["status"] == "waiting"
    assert editor.post(SUGGEST).json() == run
    assert editor.get(SUGGEST).json() == [run]
    db.execute(delete(ResearchRun))
    db.commit()
    for number in range(MAX_COMPETITORS):
        editor.post(LIST, json={"name": f"C{number}"})
    full = editor.post(SUGGEST)
    assert full.status_code == 409
    assert "Remove one first" in full.json()["detail"]


def test_an_incomplete_profile_stops_both(editor, delta, db):
    db.execute(update(BusinessProfile).values(industry=None))
    db.commit()
    for url in (SUGGEST, f"{RESEARCH}/{delta['id']}"):
        response = editor.post(url)
        assert response.status_code == 409
        assert response.json()["detail"].endswith("missing: industry.")


def test_reading_their_website_text(editor, delta, db, two_companies):
    add_text(db, two_companies[0], delta["id"], 3)
    url = f"{LIST}/{delta['id']}/website"
    first = editor.get(url, params={"limit": 2}).json()
    assert first[0] == {"position": 1, "location": SITE, "text": "Text 1"}
    rest = editor.get(url, params={"after": 2}).json()
    assert [section["text"] for section in first + rest] == [
        "Text 1",
        "Text 2",
        "Text 3",
    ]


@pytest.mark.parametrize(
    ("website", "kept"),
    [(f"{SITE}shop", 1), ("https://other.example/", 0), (None, 0)],
)
def test_text_of_another_website_does_not_stay(
    editor, delta, db, two_companies, website, kept
):
    add_text(db, two_companies[0], delta["id"])
    url = f"{LIST}/{delta['id']}"
    assert editor.put(url, json=delta | {"website": website}).status_code == 200
    assert db.scalar(select(func.count(CompetitorSection.id))) == kept


@pytest.mark.parametrize("role", [*Role, None])
def test_who_may_do_what(editor, delta, sign_in, two_companies, db, role):
    item_id = suggested(db, two_companies[0])
    client = sign_in(role, two_companies[0])
    can_read = 403 if role is None else 200
    allowed = role in {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}
    for url in (
        SUGGEST,
        f"{RESEARCH}/{delta['id']}",
        f"{LIST}/{delta['id']}/website",
    ):
        assert client.get(url).status_code == can_read
    for url in (SUGGEST, f"{RESEARCH}/{delta['id']}"):
        assert client.post(url).status_code == (202 if allowed else 403)
    confirmed = client.post(f"{LIST}/{item_id}/confirm", json={"version": 1})
    assert confirmed.status_code == (200 if allowed else 403)


def test_another_company_cannot_reach_it(editor, delta, sign_in, two_companies, db):
    add_text(db, two_companies[0], delta["id"])
    editor.post(f"{RESEARCH}/{delta['id']}")
    fill_profile(db, two_companies[1])
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    url = f"{RESEARCH}/{delta['id']}"
    assert other.get(url).status_code == 404
    assert other.post(url).status_code == 404
    assert other.get(f"{LIST}/{delta['id']}/website").status_code == 404
    confirm = other.post(f"{LIST}/{delta['id']}/confirm", json={"version": 1})
    assert confirm.status_code == 404


# The workflow and the worker, with saved data


@pytest.fixture
def world(test_engine, monkeypatch):
    """Two companies with a competitor each. The workflow runs in this program."""
    monkeypatch.setattr(worker, "engine", test_engine)
    monkeypatch.setattr(
        worker,
        "run_research",
        lambda *ids: research_flow.answer(test_engine, *ids),
    )
    try:
        with Session(test_engine, expire_on_commit=False) as db:
            user = User(email="c@example.com", full_name="C", password_hash="x")
            companies = [Company(name="Gamma Bakery"), Company(name="Rival Shoes")]
            db.add_all([user, *companies])
            db.commit()
            for company, word in zip(companies, ("Gamma", "Rival"), strict=True):
                fill_profile(db, company, word)
            competitors = [
                Competitor(
                    company_id=company.id, name=f"Against {company.name}", website=SITE
                )
                for company in companies
            ]
            db.add_all(competitors)
            db.commit()
            yield World(db, user, companies, competitors)
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


class World:
    def __init__(self, db, user, companies, competitors):
        self.db, self.user = db, user
        self.companies, self.competitors = companies, competitors

    def ask_for(self, kind, index=0):
        run = ResearchRun(
            company_id=self.companies[index].id,
            kind=kind,
            competitor_id=self.competitors[index].id
            if kind is ResearchKind.COMPETITOR
            else None,
            requested_by_id=self.user.id,
        )
        self.db.add(run)
        self.db.commit()
        return run

    def work(self):
        worker.do_waiting_work()
        self.db.rollback()
        self.db.expire_all()

    def rows(self, model):
        return self.db.scalars(select(model).order_by(model.id)).all()


def website_says(monkeypatch, answer):
    asked = []

    def read(url, max_pages, articles):
        assert articles
        asked.append((url, max_pages))
        return answer(url) if callable(answer) else answer

    monkeypatch.setattr(worker, "read_website", read)
    monkeypatch.setattr(
        worker, "embed_in_separate_program", lambda texts: [b"1234"] * len(texts)
    )
    return asked


def real_ai(monkeypatch, reply):
    """An AI that is not a mock. Returns what it was told."""
    told = []

    def ask(task, facts):
        told.append(facts)
        return ai.Result(reply(task), "test-model", is_sample=False)

    monkeypatch.setattr(ai, "ask", ask)
    return told


PAGES = {"sections": [{"location": SITE, "text": "Cheap bread"}]}


def test_their_website_is_read_and_samples_are_saved(world, monkeypatch):
    asked = website_says(monkeypatch, PAGES)
    run = world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert asked == [(SITE, 10)]
    assert (run.status, run.error) == (ResearchStatus.READY, None)
    assert (run.is_sample, run.model) == (True, "mock")
    assert "competitor_website" not in run.gaps
    findings = world.rows(ResearchFinding)
    assert tuple(f.category for f in findings) == research_tasks.COMPETITOR
    assert "Against Gamma" in findings[0].summary
    [section] = world.rows(CompetitorSection)
    assert (section.text, section.location) == ("Cheap bread", SITE)
    assert section.competitor_id == world.competitors[0].id
    # Kept apart from what the company says about itself.
    assert world.rows(DocumentSection) == []


def test_the_ai_is_told_about_the_right_competitor(world, monkeypatch):
    website_says(monkeypatch, PAGES)
    told = real_ai(
        monkeypatch,
        lambda task: task.answer(findings=[finding("A", category="products")]),
    )
    for index in range(2):
        world.ask_for(ResearchKind.COMPETITOR, index)
    world.work()
    first, second = told
    assert first["competitor"] == "Against Gamma Bakery"
    assert first["competitor_pages"] == PAGES["sections"]
    assert first["company"] == "Gamma Bakery"
    assert "Rival" not in str(first) and "Gamma" not in str(second)


def test_a_website_that_cannot_be_read_does_not_stop_it(world, monkeypatch):
    website_says(monkeypatch, {"error": "It is too slow."})
    run = world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert run.status is ResearchStatus.READY
    assert "could not be read. It is too slow." in run.error
    assert "Older text" not in run.error
    assert "competitor_website" in run.gaps


def test_older_text_is_better_than_nothing(world, monkeypatch):
    website_says(monkeypatch, PAGES)
    world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    website_says(monkeypatch, {"error": "Offline."})
    run = world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert run.error.endswith("Offline. Older text from it was used.")
    assert "competitor_website" not in run.gaps
    assert [s.text for s in world.rows(CompetitorSection)] == ["Cheap bread"]
    # The next time it works again, the text is replaced.
    new = {"sections": [{"location": SITE, "text": "New bread"}]}
    website_says(monkeypatch, new)
    run = world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert run.error is None
    assert [s.text for s in world.rows(CompetitorSection)] == ["New bread"]


def test_no_website_is_a_gap(world, monkeypatch):
    asked = website_says(monkeypatch, PAGES)
    world.competitors[0].website = None
    run = world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert (run.status, run.error, asked) == (ResearchStatus.READY, None, [])
    assert "competitor_website" in run.gaps


@pytest.mark.parametrize("change", ["removed", "another website"])
def test_a_change_while_their_website_is_read(world, monkeypatch, test_engine, change):
    competitor_id = world.competitors[0].id

    def read(url):
        with test_engine.begin() as connection:
            connection.execute(
                delete(Competitor).where(Competitor.id == competitor_id)
                if change == "removed"
                else update(Competitor)
                .where(Competitor.id == competitor_id)
                .values(website="https://other.example/")
            )
        return PAGES

    website_says(monkeypatch, read)
    world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert world.rows(CompetitorSection) == []
    assert len(world.rows(ResearchRun)) == (0 if change == "removed" else 1)


def test_samples_are_suggested_once(world):
    run = world.ask_for(ResearchKind.SUGGESTIONS)
    world.work()
    assert (run.status, run.is_sample) == (ResearchStatus.READY, True)
    mine = [
        c for c in world.rows(Competitor) if c.company_id == world.companies[0].id
    ]
    assert [c.name for c in mine[1:]] == [f"Sample competitor {x}" for x in "ABC"]
    assert all(c.is_sample and not c.is_confirmed for c in mine[1:])
    assert "not a real company" in mine[1].notes
    before = len(world.rows(Competitor))
    again = world.ask_for(ResearchKind.SUGGESTIONS)
    world.work()
    assert again.status is ResearchStatus.READY
    assert len(world.rows(Competitor)) == before


def suggestions(*names):
    return research_tasks.SuggestedCompetitors(
        competitors=[{"name": name, "reason": "Why"} for name in names]
    )


def test_suggestions_leave_out_known_names_and_keep_the_limit(world, monkeypatch):
    company_id = world.companies[0].id
    world.db.add_all(
        Competitor(company_id=company_id, name=f"C{n}")
        for n in range(MAX_COMPETITORS - 3)
    )
    told = real_ai(
        monkeypatch, lambda task: suggestions("AGAINST gamma bakery", "X", "Y", "Z")
    )
    world.ask_for(ResearchKind.SUGGESTIONS)
    world.work()
    mine = [c for c in world.rows(Competitor) if c.company_id == company_id]
    assert len(mine) == MAX_COMPETITORS
    assert [(c.name, c.is_confirmed, c.is_sample) for c in mine[-2:]] == [
        ("X", False, False),
        ("Y", False, False),
    ]
    known = told[0]["known_competitors"]
    assert known[0] == "Against Gamma Bakery"
    assert "Against Rival Shoes" not in known


def test_no_suggestions_is_an_answer_too(world, monkeypatch):
    told = real_ai(monkeypatch, lambda task: suggestions())
    run = world.ask_for(ResearchKind.SUGGESTIONS)
    world.work()
    assert (run.status, len(told)) == (ResearchStatus.READY, 1)


def test_the_real_ai_does_not_research_a_sample(world, monkeypatch):
    website_says(monkeypatch, PAGES)
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    world.competitors[0].is_sample = True
    run = world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert run.status is ResearchStatus.FAILED
    assert "only a sample" in run.error
