"""Ideas for topics: pages of competitors, and searching for a subject."""

from datetime import timedelta

import pytest
from sqlalchemy import delete, select, update

import worker
from app import drafts, embeddings, planning
from app.models import (
    Audience,
    Competitor,
    CompetitorSection,
    DocumentSection,
    Product,
    ResearchKind,
    Role,
    Topic,
)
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


# The company's own knowledge, and "My topics"


def test_ideas_from_products_and_documents(social, db, two_companies):
    company = two_companies[0]
    db.add_all(
        [
            Product(company_id=company.id, kind="product", name="Rye", description="Dark"),
            Product(company_id=two_companies[1].id, kind="product", name="Secret"),
        ]
    )
    db.commit()
    long = " and much more about it" * 3
    add_document(db, company, [f"# How we bake\nSlowly{long}", "Too short"], [None] * 2)
    add_document(db, two_companies[1], [f"Secret\nplan{long}"], [None])
    db.add(Audience(company_id=company.id, name="Families"))
    db.commit()
    rye, bake, family, questions = social.get("/api/ideas/knowledge").json()
    assert rye["title"] == "Meet our product: Rye"
    assert (rye["text"], rye["source"]) == ("Dark", "Your products")
    assert family["title"] == "Rye for Families"
    assert questions["title"] == "Your questions about Rye"
    assert bake["title"] == "How we bake" and bake["text"].startswith("Slowly")
    assert "Handbook.pdf" in bake["source"]
    db.execute(update(DocumentSection).values(is_used=False))
    db.commit()
    assert len(social.get("/api/ideas/knowledge").json()) == 3


PAGE = "Our bread is made with flour from the village next to ours."


def add_website(db, company, pages):
    website = add_document(db, company, list(pages.values()), [None] * len(pages), "W")
    website.kind, website.url = "website", "https://own.example/"
    for section, path in zip(
        db.scalars(
            select(DocumentSection)
            .where(DocumentSection.document_id == website.id)
            .order_by(DocumentSection.position)
        ),
        pages,
        strict=True,
    ):
        section.location = f"https://own.example{path.partition('#')[0]}"
    db.commit()


def test_ideas_from_the_own_website(social, sign_in, db, two_companies):
    company = two_companies[0]
    nothing = {"address": None, "website": None, "pages": 0, "ideas": []}
    assert social.get("/api/ideas/website").json() == nothing
    add_website(
        db,
        company,
        {
            "/": f"Home | {company.name}\n{PAGE} Come and taste it.",
            "/bread": f"Bread | {company.name}\nShort\nWhy is rye healthy?\n{PAGE}",
            # The same page goes on in the next section.
            "/bread#2": f"Bread | {company.name}\nHow we bake\n{PAGE}\n- {PAGE}",
            "/contact": f"Contact\n{PAGE}",
            "/blog/rye": f"Ten years of rye\n{PAGE}\nShop now\n| a | {PAGE} |\n"
            f"Dec. 31, 2026, noon by Asha\n{PAGE}",
        },
    )
    found = social.get("/api/ideas/website").json()
    assert (found["website"]["status"], found["pages"]) == ("ready", 3)
    assert [idea["title"] for idea in found["ideas"]] == [
        "Ten years of rye",  # articles first
        PAGE,  # "Home" says nothing
        "Why is rye healthy?",
        "How we bake",
    ]
    rye = found["ideas"][0]["text"]
    assert rye == f"{PAGE}\nDec. 31, 2026, noon by Asha\n{PAGE}"  # without the button
    bake = found["ideas"][-1]
    assert bake["text"] == f"{PAGE}\n- {PAGE}"
    assert bake["source"] == "https://own.example/bread"
    # It can become a post, and is not in the other list as well.
    source = {"document_section_id": bake["document_section_id"]}
    idea = save(social, bake["title"], text=bake["text"], **source).json()
    draft = social.post("/api/quick-posts/draft", json={"saved_idea_id": idea["id"]})
    assert draft.json()["text"].startswith(PAGE)
    assert social.get("/api/ideas/knowledge").json() == []
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.get("/api/ideas/website").json() == nothing


def save(client, title="Rye bread", **source):
    return client.post("/api/ideas/saved", json={"title": title} | source)


def saved(client):
    return client.get("/api/ideas/saved").json()


def test_collecting_topics(social, db, two_companies):
    product = Product(company_id=two_companies[0].id, kind="product", name="Rye")
    db.add(product)
    db.commit()
    source = {"product_id": product.id}
    first = save(social, text="Dark", **source)
    assert first.status_code == 201
    assert first.json()["evidence"] == [{"kind": "profile", "label": "Rye"}]
    assert first.json()["source_key"] == f"product_id:{product.id}"
    assert save(social, **source).json() == first.json()  # a second click
    # Another topic about the same product is not the same.
    another = save(social, "Rye for families", **source).json()
    assert another["id"] != first.json()["id"]
    social.delete(f"/api/ideas/saved/{another['id']}")
    own = save(social, "My own subject").json()
    assert (own["evidence"], own["source_key"]) == ([], None)
    assert [idea["id"] for idea in saved(social)] == [own["id"], first.json()["id"]]
    assert social.delete(f"/api/ideas/saved/{own['id']}").status_code == 204
    assert social.delete(f"/api/ideas/saved/{own['id']}").status_code == 404
    assert saved(social) == [first.json()]


def test_what_cannot_be_collected(social, monkeypatch):
    assert save(social, product_id=999999).status_code == 404
    assert save(social, product_id=1, document_section_id=1).status_code == 422
    assert save(social, " ").status_code == 422
    monkeypatch.setattr("app.ideas.MAX_SAVED", 1)
    save(social)
    assert save(social, "Another").status_code == 409


def test_my_topics_of_another_company(social, sign_in, two_companies):
    idea = save(social).json()
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert saved(other) == []
    assert other.delete(f"/api/ideas/saved/{idea['id']}").status_code == 404
    viewer = sign_in(Role.VIEWER, two_companies[0])
    assert saved(viewer) == [idea]
    assert save(viewer).status_code == 403


def week(client, count=5):
    return client.get("/api/ideas/week", params={"count": count})


def test_topics_and_days_for_a_week(social, db, two_companies):
    company = two_companies[0]
    db.add(Product(company_id=company.id, kind="product", name="Rye", description="Dark"))
    db.commit()
    add_website(db, company, {"/news/flour": f"Our flour\n{PAGE}"})
    first = save(social, "Collected first").json()
    second = save(social, "Collected second").json()
    answer = week(social).json()
    titles = [topic["title"] for topic in answer["topics"]]
    # What people collected, and then the website and the products in turn.
    assert titles[:4] == [
        "Collected first",
        "Collected second",
        "Our flour",
        "Meet our product: Rye",
    ]
    assert [t["saved_idea_id"] for t in answer["topics"][:3]] == [
        first["id"],
        second["id"],
        None,
    ]
    assert len(set(titles)) == len(titles)
    # A saved one is not suggested twice, and nothing was saved by looking.
    save(social, "Our flour")
    again = [topic["title"] for topic in week(social).json()["topics"]]
    assert again.count("Our flour") == 1
    assert len(saved(social)) == 3


@pytest.mark.parametrize(
    ("count", "after"), [(3, [1, 3, 5]), (5, [1, 2, 3, 5, 6]), (7, [1, 2, 3, 4, 5, 6, 7])]
)
def test_the_days_are_spread_over_the_week(social, count, after):
    days = [item["day"] for item in week(social, count).json()["days"]]
    assert days == [(TODAY + timedelta(days=n)).isoformat() for n in after]


def test_days_with_a_post_are_left_out(social, monkeypatch):
    days = [TODAY + timedelta(days=number) for number in (2, 6, 9, 10)]
    monkeypatch.setattr(drafts, "_free_days", lambda db: days)
    found = [item["day"] for item in week(social, 3).json()["days"]]
    assert found == [day.isoformat() for day in days[:3]]


def test_who_sees_the_week(social, sign_in, two_companies):
    save(social, "Only ours")
    assert week(social, 0).status_code == week(social, 15).status_code == 422
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert week(other).json()["topics"] == []
