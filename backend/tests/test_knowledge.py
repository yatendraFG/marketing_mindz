"""Uses the real search model, which must be in the models folder."""

import pytest
from sqlalchemy import update

from app import embeddings, knowledge
from app.models import (
    Document,
    DocumentKind,
    DocumentSection,
    DocumentStatus,
    Role,
    User,
)

URL = "/api/knowledge/search"
TEXTS = [
    "Customers can return any unopened product within 14 days for a refund.",
    "Item | Price\nSourdough bread | 180\nCroissant | 90",
    "Our shop in Pune is open from 7 am to 9 pm, Monday to Saturday.",
    "In 2027 we plan to open two more shops and start home delivery.",
]


@pytest.fixture(scope="module")
def vectors():
    """Made the way the worker does it, in a separate program."""
    return embeddings.embed_in_separate_program(TEXTS)


def add_document(db, company, texts, vectors, name="Handbook.pdf"):
    user = User(email=f"{name}{company.id}@x.example", full_name="U", password_hash="x")
    db.add(user)
    db.flush()
    document = Document(
        company_id=company.id,
        name=name,
        kind=DocumentKind.PDF,
        size=1,
        storage_key=f"{name}{company.id}",
        status=DocumentStatus.READY,
        uploaded_by_id=user.id,
    )
    db.add(document)
    db.flush()
    db.add_all(
        DocumentSection(
            company_id=company.id,
            document_id=document.id,
            position=position,
            location=f"Page {position}",
            text=text,
            embedding=vector,
        )
        for position, (text, vector) in enumerate(zip(texts, vectors, strict=True), 1)
    )
    db.commit()
    return document


@pytest.fixture
def viewer(db, two_companies, sign_in, vectors):
    viewer = sign_in(Role.VIEWER, two_companies[0])
    viewer.document = add_document(db, two_companies[0], TEXTS, vectors)
    return viewer


def ask(client, question, **values):
    return client.post(URL, json={"question": question} | values)


@pytest.mark.parametrize(
    ("question", "page"),
    [
        ("Can I get my money back?", 1),
        ("how much does a croissant cost", 2),
        ("opening hours", 3),
        ("what are the expansion goals", 4),
    ],
)
def test_finds_the_meaning_and_not_only_the_same_words(viewer, question, page):
    best = ask(viewer, question).json()[0]
    assert best["location"] == f"Page {page}"
    assert best["text"] == TEXTS[page - 1]
    assert best["document_name"] == "Handbook.pdf"
    assert best["document_id"] == viewer.document.id


def test_the_best_come_first_and_the_limit_counts(viewer):
    found = ask(viewer, "bakery shop in Pune", limit=20).json()
    scores = [section["score"] for section in found]
    assert len(found) > 1
    assert scores == sorted(scores, reverse=True)
    assert min(scores) >= knowledge.MIN_SCORE
    assert ask(viewer, "bakery shop in Pune", limit=1).json() == found[:1]


def test_nothing_is_found_rather_than_something_unrelated(viewer):
    assert ask(viewer, "quantum physics lecture").json() == []


def test_text_that_is_switched_off_is_ignored(viewer, db):
    question = "Can I get my money back?"
    first = ask(viewer, question).json()[0]
    db.execute(
        update(DocumentSection)
        .where(DocumentSection.id == first["id"])
        .values(is_used=False)
    )
    db.commit()
    assert first["id"] not in [s["id"] for s in ask(viewer, question).json()]


def test_old_text_is_still_found_while_a_website_is_read_again(viewer, db):
    for status in (DocumentStatus.WAITING, DocumentStatus.READING):
        db.execute(update(Document).values(status=status))
        db.commit()
        assert ask(viewer, "opening hours").json()[0]["location"] == "Page 3"


def test_companies_never_find_each_other(viewer, db, two_companies, sign_in, vectors):
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert ask(other, "Can I get my money back?").json() == []

    # Even with the very same text, each finds only their own.
    theirs = add_document(db, two_companies[1], TEXTS, vectors, "Theirs.pdf")
    for client, document in ((viewer, viewer.document), (other, theirs)):
        found = ask(client, "Can I get my money back?", limit=20).json()
        assert {section["document_id"] for section in found} == {document.id}


@pytest.mark.parametrize("role", [*Role, None])
def test_everyone_in_the_company_may_search(sign_in, two_companies, role):
    client = sign_in(role, two_companies[0])
    assert ask(client, "anything").status_code == (403 if role is None else 200)


@pytest.mark.parametrize(
    "values", [{"question": " "}, {"question": "a" * 501}, {"limit": 0}, {"limit": 21}]
)
def test_bad_input_is_refused(viewer, values):
    assert viewer.post(URL, json={"question": "x"} | values).status_code == 422


def test_a_clear_message_without_the_model(viewer, monkeypatch):
    def offline():
        raise OSError("private path")

    monkeypatch.setattr(embeddings, "_load", offline)
    response = ask(viewer, "opening hours")
    assert response.status_code == 503
    assert "internet once" in response.json()["detail"]
    assert "private path" not in response.text


def test_very_long_and_foreign_text_gets_a_vector_too():
    vectors = embeddings.embed_in_separate_program(["ताज़ी रोटी " * 200, "🌱", "a"])
    assert [len(vector) for vector in vectors] == [384 * 4] * 3
