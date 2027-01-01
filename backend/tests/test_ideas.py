"""Ideas for topics: pages of competitors, and searching for a subject."""

import pytest
from sqlalchemy import delete, select

import worker
from app import embeddings, planning
from app.models import Competitor, CompetitorSection, ResearchKind, Role, Topic
from tests.test_competitor_research import website_says, world  # noqa: F401
from tests.test_knowledge import TEXTS, add_document
from tests.test_topics_api import NEW, TODAY, approve_strategy

SITE = "https://delta.example"
PAGES = {
    "/": "Delta | Delta Bakes\nWelcome",
    "/about": "About us | Delta Bakes\nSince 1990",
    "/contact-us": "Contact | Delta Bakes\nCall us",
    "/privacy-policy": "Privacy\nWe keep nothing",
    "/blog/diwali": "Diwali gift boxes | Delta Bakes\nSweet boxes for Diwali\nand offices",
}


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    monkeypatch.setattr(planning, "company_today", lambda db: TODAY)


def add_competitor(db, company, pages=PAGES, name="Delta", embed=False, **values):
    competitor = Competitor(company_id=company.id, name=name, **values)
    db.add(competitor)
    db.flush()
    texts = list(pages.values())
    vectors = embeddings.embed_in_separate_program(texts) if embed else [None] * 9
    db.add_all(
        CompetitorSection(
            company_id=company.id,
            competitor_id=competitor.id,
            position=position,
            location=SITE + path,
            text=text,
            embedding=vector,
        )
        for position, ((path, text), vector) in enumerate(
            zip(pages.items(), vectors, strict=False), 1
        )
    )
    db.commit()
    return competitor


@pytest.fixture
def social(sign_in, two_companies, db):
    client = sign_in(Role.SOCIAL_MEDIA_MANAGER, two_companies[0])
    approve_strategy(db, two_companies[0], client.user_id)
    return client


def ideas(client):
    response = client.get("/api/ideas/competitors")
    assert response.status_code == 200
    return response.json()


def test_pages_of_competitors_as_ideas(social, db, two_companies):
    delta = add_competitor(db, two_companies[0])
    article, about = ideas(social)  # an article first, and no home or contact page
    assert article == {
        "competitor_id": delta.id,
        "competitor": "Delta",
        "title": "Diwali gift boxes",
        "url": f"{SITE}/blog/diwali",
        "text": "Sweet boxes for Diwali and offices",
        "topic_id": None,
    }
    assert about["title"] == "About us"


def test_a_long_page_is_one_short_idea(social, db, two_companies):
    company = two_companies[0]
    delta = add_competitor(db, company, {"/news/a": "Shop - open\n" + "word " * 190})
    section = {"company_id": company.id, "competitor_id": delta.id}
    db.add(
        CompetitorSection(
            **section, position=2, location=f"{SITE}/news/a", text="Shop - open\nMore"
        )
    )
    db.commit()
    [idea] = ideas(social)
    assert idea["title"] == "Shop - open"  # only one page ends like this
    assert len(idea["text"]) <= 300 and idea["text"].endswith("…")


def test_what_is_never_an_idea(social, db, two_companies):
    add_competitor(db, two_companies[0], name="Suggested", is_confirmed=False)
    add_competitor(db, two_companies[0], name="Sample", is_sample=True)
    add_competitor(db, two_companies[1], name="Of another company")
    assert ideas(social) == []
    for body in ({"competitor_url": f"{SITE}/about"}, {"document_section_id": 1}):
        assert social.post("/api/topics", json=NEW | body).status_code == 404
    assert db.scalars(select(Topic)).all() == []


def test_a_topic_from_an_idea_names_its_source(social, db, two_companies):
    add_competitor(db, two_companies[0])
    url = f"{SITE}/blog/diwali"
    made = social.post("/api/topics", json=NEW | {"competitor_url": url})
    assert made.status_code == 201
    topic = made.json()
    assert topic["evidence"] == [{"kind": "competitor", "label": "Delta", "url": url}]
    assert topic["status"] == "in_review"  # a person still has to approve it
    assert [idea["topic_id"] for idea in ideas(social)] == [topic["id"], None]
    # Evidence stays when the competitor's pages are gone.
    db.execute(delete(Competitor))
    db.commit()
    assert social.get(f"/api/topics/{topic['id']}").json()["evidence"][0]["url"] == url


def test_evidence_cannot_be_invented(social, db, two_companies):
    made = {"kind": "document", "label": "Fake"}
    topic = social.post("/api/topics", json=NEW | {"evidence": [made]}).json()
    assert topic["evidence"] == []
    both = {"competitor_url": SITE, "document_section_id": 1}
    assert social.post("/api/topics", json=NEW | both).status_code == 422


def test_searching_for_a_subject(social, db, two_companies, sign_in):
    vectors = embeddings.embed_in_separate_program(TEXTS)
    document = add_document(db, two_companies[0], TEXTS, vectors)
    add_competitor(db, two_companies[0], embed=True)
    add_competitor(db, two_companies[1], name="Secret", embed=True)
    add_competitor(db, two_companies[0], name="Not read yet")
    body = {"question": "gifts for the Diwali festival"}
    found = social.post("/api/ideas/search", json=body).json()
    best = found["competitors"][0]
    assert (best["competitor"], best["url"]) == ("Delta", f"{SITE}/blog/diwali")
    assert {page["competitor"] for page in found["competitors"]} == {"Delta"}

    body = {"question": "When is the shop in Pune open?"}
    own = social.post("/api/ideas/search", json=body).json()["own"][0]
    assert own["document_id"] == document.id
    source = {"document_section_id": own["id"]}
    topic = social.post("/api/topics", json=NEW | source).json()
    assert topic["evidence"] == [{"kind": "document", "label": "Handbook.pdf"}]
    stranger = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    approve_strategy(db, two_companies[1], stranger.user_id)
    assert stranger.post("/api/topics", json=NEW | source).status_code == 404


def test_nothing_is_known(social):
    found = social.post("/api/ideas/search", json={"question": "Diwali"})
    assert found.json() == {"own": [], "competitors": []}


def test_the_search_model_is_missing(social, db, two_companies, monkeypatch):
    add_competitor(db, two_companies[0], embed=True)

    def missing(question):
        raise embeddings.ModelUnavailable("offline")

    monkeypatch.setattr(embeddings, "embed_question", missing)
    response = social.post("/api/ideas/search", json={"question": "Diwali"})
    assert response.status_code == 503


def test_the_worker_prepares_the_search(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worker, "SECTIONS_AT_ONCE", 2)
    pages = [{"location": f"{SITE}/{n}", "text": f"Text {n}"} for n in range(3)]
    website_says(monkeypatch, {"sections": pages})
    given = []

    def embed(texts):
        given.append(texts)
        return [text[-1].encode() * 4 for text in texts]

    monkeypatch.setattr(worker, "embed_in_separate_program", embed)
    for index in range(2):  # two companies
        world.ask_for(ResearchKind.COMPETITOR, index)
    world.work()
    sections = world.rows(CompetitorSection)
    assert len(sections) == 6
    assert all(s.embedding == s.text[-1].encode() * 4 for s in sections)
    assert [len(texts) for texts in given] == [2, 1, 2, 1]
    world.work()
    assert len(given) == 4  # nothing left to do


def test_without_the_search_model_the_text_is_still_saved(world, monkeypatch):  # noqa: F811
    website_says(monkeypatch, {"sections": [{"location": SITE, "text": "Text"}]})

    def missing(texts):
        raise embeddings.ModelUnavailable("offline")

    pauses = []
    monkeypatch.setattr(worker, "embed_in_separate_program", missing)
    monkeypatch.setattr(worker.time, "sleep", pauses.append)
    run = world.ask_for(ResearchKind.COMPETITOR)
    world.work()
    assert run.status == "ready"
    assert [s.embedding for s in world.rows(CompetitorSection)] == [None]
    assert len(pauses) == 1
