"""A ready post for a topic: only from what the company wrote itself."""

from datetime import date
from types import SimpleNamespace

import pytest

from app import drafts, embeddings, planning
from app.models import (
    Audience,
    BrandGuidelines,
    BusinessProfile,
    Product,
    Role,
)
from app.platforms import x_length
from tests.test_ideas import SITE, add_competitor, fixed_day  # noqa: F401
from tests.test_publishing import LATER, clock, connect  # noqa: F401
from tests.test_knowledge import add_document
from tests.test_quick_posts import URL, make, social  # noqa: F401

ABOUT = "We bake every morning. Our flour comes from the village."


@pytest.fixture
def bakery(db, two_companies):
    company = two_companies[0]
    db.add_all(
        [
            BusinessProfile(
                company_id=company.id,
                about=ABOUT,
                industry="Food",
                category="Craft bakery",
                location="Pune, India",
                website="https://bakery.example",
            ),
            Product(
                company_id=company.id,
                kind="product",
                name="Rye bread",
                description="Dark and soft. Baked at 7 every day.\n- Keeps for a week",
            ),
            Audience(company_id=company.id, name="Families"),
        ]
    )
    db.commit()
    return company


def write(client, **values):
    return client.post(f"{URL}/draft", json=values)


def save(client, title, **values):
    return client.post("/api/ideas/saved", json={"title": title} | values).json()["id"]


def save_product_idea(client, number=0):
    idea = client.get("/api/ideas/knowledge").json()[number]
    values = {name: idea[name] for name in ("text", "product_id")}
    return save(client, idea["title"], **values)


def test_a_topic_becomes_a_post(social, bakery):
    idea = save_product_idea(social)
    draft = write(social, saved_idea_id=idea).json()
    assert draft["title"] == "Meet our product: Rye bread"
    assert draft["text"] == (
        "Dark and soft. Baked at 7 every day.\nKeeps for a week\n\n"
        "Find out more: https://bakery.example"
    )
    assert draft["hashtags"][:2] == ["RyeBread", "CraftBakery"]  # not "Product"
    assert {"CraftBakery", "Food", "Pune"} <= set(draft["hashtags"])
    assert (draft["notes"], draft["own_texts"]) == ([], {})
    again = write(social, saved_idea_id=idea, version=1).json()
    assert again["text"] != draft["text"] and "Dark and soft." in again["text"]
    # It can be posted as it is, with the title as the first line.
    sent = {name: draft[name] for name in ("title", "text", "hashtags")}
    [post] = make(social, saved_idea_id=idea, at=LATER, **sent).json()
    content = social.get(f"/api/contents/{post['content_id']}").json()
    assert content["caption"].startswith("Meet our product: Rye bread\n\nDark")
    assert content["hashtags"] == draft["hashtags"]
    assert write(social, saved_idea_id=idea).status_code == 404  # used up
    topic = write(social, topic_id=post["topic_id"]).json()
    assert topic["title"] == draft["title"]
    assert topic["day"] == LATER[:10]  # the day of the topic


def test_questions_end_with_a_question(social, bakery):
    draft = write(social, saved_idea_id=save_product_idea(social, 2)).json()
    assert draft["text"].endswith("Ask us in the comments.")


def test_an_own_subject(social, bakery, db):
    draft = write(social, title="Diwali offers").json()
    assert draft["text"].startswith(ABOUT)
    assert "business profile" in draft["notes"][0]
    assert draft["hashtags"][:2] == ["Diwali", "Offers"]
    text = "Diwali offers\nSweet boxes for Diwali cost less in October."
    add_document(db, bakery, [text], embeddings.embed_in_separate_program([text]))
    draft = write(social, title="Diwali offers").json()
    assert draft["text"].startswith("Sweet boxes for Diwali cost less")
    assert "Handbook.pdf" in draft["notes"][0]


def test_nothing_is_made_up(social):
    draft = write(social, title="Diwali offers").json()
    assert draft["text"] == "" and "Write the text yourself" in draft["notes"][0]


def test_a_competitor_gives_only_the_idea(social, bakery, db):
    add_competitor(db, bakery)
    url = f"{SITE}/blog/diwali"
    idea = save(social, "Diwali boxes by Delta", competitor_url=url)
    draft = write(social, saved_idea_id=idea).json()
    assert draft["title"] == "" and "Delta" in draft["notes"][0]
    assert draft["text"].startswith(ABOUT)
    assert "Delta" not in draft["hashtags"] and "Diwali" in draft["hashtags"]


def test_banned_words_are_no_hashtags(social, bakery, db):
    db.add(BrandGuidelines(company_id=bakery.id, banned_words=["cheap"]))
    db.commit()
    assert "Cheap" not in write(social, title="Cheap bread").json()["hashtags"]


def test_a_shorter_text_for_x(social, bakery, db):
    connect(social, "x")
    long = " ".join(f"Sentence number {number} is here." for number in range(40))
    idea = save(social, "Long story", text=long)
    draft = write(social, saved_idea_id=idea).json()
    assert list(draft["own_texts"]) == ["x"] and len(draft["text"]) < 480
    short = draft["own_texts"]["x"]
    assert short.startswith("Long story\n\nSentence") and short.endswith("here.")
    body = {"platforms": ["x"]} | {
        name: draft[name] for name in ("title", "text", "hashtags", "own_texts")
    }
    [x] = social.post(f"{URL}/check", json=body).json()
    assert x["problems"] == [] and x["length"] == x_length(x["text"]) <= 280
    assert write(social, saved_idea_id=idea, version=1).json()["text"] != draft["text"]


def test_the_next_free_day(social, bakery, monkeypatch):
    monkeypatch.setattr(planning, "company_today", lambda db: date(2027, 2, 9))
    assert write(social, title="Bread").json()["day"] == "2027-02-10"
    assert make(social, at=LATER).status_code == 201  # on this day
    assert write(social, title="Bread").json()["day"] == "2027-02-11"


def test_wrong_requests(social, sign_in, two_companies, bakery):
    idea = save_product_idea(social)
    for wrong in ({}, {"title": " "}, {"title": "a", "topic_id": 1}):
        assert write(social, **wrong).status_code == 422
    assert write(social, topic_id=999999).status_code == 404
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert write(other, saved_idea_id=idea).status_code == 404
    assert "Food" not in write(other, title="Rye bread").json()["hashtags"]
    viewer = sign_in(Role.VIEWER, two_companies[0])
    assert write(viewer, title="a").status_code == 403


def test_hindi_hashtags_and_sentences():
    assert drafts.hashtags_for("दिवाली मिठाई", [], [], []) == ["दिवाली", "मिठाई"]
    assert [text for _, text in drafts.sentences_of("पहला। दूसरा।")] == [
        "पहला।",
        "दूसरा।",
    ]


def test_an_unfinished_sentence_is_left_out():
    assert drafts.sentences_of("Whole one. Half of…") == [(0, "Whole one.")]
    assert drafts.sentences_of("Half of…") == [(0, "Half of…")]


def test_several_posts_about_one_topic(social, bakery, monkeypatch):
    monkeypatch.setattr(drafts, "MAX_TEXT", 30)  # so that the text has several parts
    idea = save_product_idea(social)
    found = [write(social, saved_idea_id=idea, version=n).json() for n in range(4)]
    assert [draft["is_repeat"] for draft in found] == [False, False, False, True]
    assert len({draft["text"].partition("\n")[0] for draft in found[:3]}) == 3
    sent = {"saved_idea_id": idea, "is_one_of_several": True, "at": LATER}
    [first] = make(social, text="One", title="First", keep_idea=True, **sent).json()
    assert [i["id"] for i in social.get("/api/ideas/saved").json()] == [idea]
    [second] = make(social, text="Two", title="Second", **sent).json()
    assert (first["topic_title"], second["topic_title"]) == ("First", "Second")
    assert social.get("/api/ideas/saved").json() == []  # the last one used it up
    topic = social.get(f"/api/topics/{first['topic_id']}").json()
    assert topic["evidence"] == [{"kind": "profile", "label": "Rye bread"}]


def test_more_posts_come_from_the_documents(social, bakery, monkeypatch):
    def found(db, title, limit):
        sections = [("Baked at 7 every day.", "old.txt"), ("Rye needs time.", "rye.txt")]
        return [
            SimpleNamespace(text=f"{text} More.", document_name=name)
            for text, name in sections
        ]

    monkeypatch.setattr(drafts, "search", found)
    idea = save(social, "Our rye bread", text="Dark and soft. Baked at 7 every day.")
    first, second, third = (
        write(social, saved_idea_id=idea, version=n).json() for n in range(3)
    )
    assert first["text"].startswith("Dark and soft.")
    assert second["text"].startswith("Rye needs time. More.")  # nothing twice
    assert "The text comes from your document “rye.txt”." in second["notes"]
    assert [p["is_repeat"] for p in (first, second, third)] == [False, False, True]


def titles(client, **values):
    return client.post(f"{URL}/titles", json=values)


def test_titles_of_possible_posts(social, sign_in, two_companies, bakery):
    text = "Dark and soft. Baked at 7 every day. Keeps for a week. Good with soup."
    idea = save(social, "Our rye bread", text=f"{text} Ask for a slice. Try it.")
    found = titles(social, saved_idea_id=idea).json()
    assert found["titles"] == [
        "Our rye bread",
        "Dark and soft",
        "Baked at 7 every day",
        "Keeps for a week",
        "Good with soup",
    ]
    assert (found["is_by_ai"], found["note"]) == (False, None)
    more = titles(social, saved_idea_id=idea, already_written=found["titles"]).json()
    assert more["titles"] == ["Ask for a slice", "Try it"] and "no more" in more["note"]
    # The post has the chosen title, and goes on after that sentence.
    chosen = {"saved_idea_id": idea, "post_title": "Keeps for a week"}
    draft = write(social, **chosen).json()
    assert draft["title"] == "Keeps for a week"
    assert draft["text"].startswith("Good with soup. Ask for a slice. Try it.")
    assert not draft["is_repeat"]
    assert write(social, version=1, **chosen).json()["is_repeat"]
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert titles(other, saved_idea_id=idea).status_code == 404


def test_titles_never_have_a_competitor_or_banned_word(social, bakery, db):
    add_competitor(db, bakery)
    db.add(BrandGuidelines(company_id=bakery.id, banned_words=["cheap"]))
    db.commit()
    url = f"{SITE}/blog/diwali"
    idea = save(social, "Diwali boxes by Delta", competitor_url=url)
    assert titles(social, saved_idea_id=idea).json()["titles"] == []
    idea = save(social, "Our bread", text="Cheap and good. Dark and soft.")
    assert titles(social, saved_idea_id=idea).json()["titles"] == [
        "Our bread",
        "Dark and soft",
    ]
