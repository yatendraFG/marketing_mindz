"""Create post: writing, approving and planning a post in one step."""

from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.config import settings
from app.models import (
    AuditLog,
    BrandGuidelines,
    Content,
    ContentReview,
    Media,
    Post,
    Role,
    Topic,
    TopicReview,
    TopicStatus,
    utc_now,
)
from tests.test_contents_api import JPG, MP4
from tests.test_contents_api import rewrite as write_content_again
from tests.test_documents import stored_files
from tests.test_ideas import SITE, add_competitor
from tests.test_publishing import (  # noqa: F401
    LATER,
    clock,
    connect,
    disconnect,
    accounts,
    posts,
    run,
)
from tests.test_topics_api import MONTH, editor, fixed_day, written  # noqa: F401

URL = "/api/quick-posts"


@pytest.fixture
def social(sign_in, two_companies, clock):
    """Somebody in a company with nothing but one connected account."""
    client = sign_in(Role.SOCIAL_MEDIA_MANAGER, two_companies[0])
    connect(client, "facebook")
    return client


def make(client, *platforms, **values):
    body = {"text": "Fresh bread today", "platforms": platforms or ("facebook",)}
    return client.post(URL, json=body | values)


def add_file(client, name="bread.jpg", content=JPG):
    return client.post("/api/media", params={"name": name}, content=content)


def count(db, model):
    return db.scalar(select(func.count(model.id)))


def test_scheduling_without_strategy_or_approval(social, db):
    response = make(social, at=LATER, text="Fresh bread\nEvery day at 7")
    assert response.status_code == 201
    [post] = response.json()
    assert (post["platform"], post["status"]) == ("facebook", "scheduled")
    assert post["topic_title"] == "Fresh bread"
    assert post["local_time"] == LATER and post["is_mock"]
    topic = social.get(f"/api/topics/{post['topic_id']}").json()
    assert (topic["status"], topic["planned_on"]) == ("approved", "2027-02-10")
    assert topic["from_current_strategy"] and not topic["is_sample"]
    [review] = topic["reviews"]  # the click was the approval
    assert review["action"] == "approved"
    content = social.get(f"/api/contents/{post['content_id']}").json()
    assert (content["status"], content["is_sample"]) == ("approved", False)
    assert content["caption"] == "Fresh bread\nEvery day at 7"
    assert [r["action"] for r in content["reviews"]] == ["approved"]
    [item] = social.get("/api/calendar", params=MONTH).json()
    assert (item["day"], item["state"]) == ("2027-02-10", "scheduled")
    logged = db.scalars(select(AuditLog.action)).all()
    assert "post_scheduled" in logged


def test_posting_now(social, run):
    [post] = make(social).json()
    assert post["status"] == "scheduled"
    run()
    [done] = posts(social, "history")
    assert (done["id"], done["status"], done["text"]) == (
        post["id"],
        "published",
        "Fresh bread today",
    )


def test_several_platforms_with_another_text_and_a_file(social, db):
    for platform in ("x", "instagram", "pinterest"):
        connect(social, platform)
    file = add_file(social).json()
    assert file["topic_id"] is None
    response = make(
        social,
        "x",
        "pinterest",
        "instagram",
        at=LATER,
        title="Bread",
        own_texts={"x": "Short"},
        media_ids=[file["id"]],
    )
    made = {post["platform"]: post for post in response.json()}
    assert len(made) == 3 and len({post["topic_id"] for post in made.values()}) == 1
    texts = {
        name: social.get(f"/api/contents/{post['content_id']}").json()
        for name, post in made.items()
    }
    assert texts["x"]["caption"] == "Short" and texts["x"]["title"] is None
    assert texts["pinterest"]["description"] == "Fresh bread today"
    assert texts["pinterest"]["title"] == "Bread"
    assert all(text["media_ids"] == [file["id"]] for text in texts.values())
    # The file belongs to this post now, and to no other one.
    again = make(social, text="Other", media_ids=[file["id"]])
    assert again.status_code == 404
    assert social.delete(f"/api/media/{file['id']}").status_code == 409


def test_all_or_nothing(social, db):
    file = add_file(social).json()
    connect(social, "x")
    for wrong in (
        {"platforms": ["facebook", "linkedin"]},  # not connected
        {"platforms": ["facebook", "x"], "text": "a" * 281},
        {"platforms": ["facebook"], "media_ids": [file["id"], 999999]},
        {"at": "2020-01-01T10:00:00"},
        {"text": "  "},
        {"platforms": []},
        {"topic": {"id": 1, "version": 1}, "saved_idea_id": 1},
        {"saved_idea_id": 999999},
    ):
        response = make(social, **wrong)
        assert response.status_code in (404, 409, 422), wrong
    db.expire_all()
    for model in (Topic, Content, Post, TopicReview, ContentReview):
        assert count(db, model) == 0
    assert db.scalar(select(Media.topic_id)) is None


def test_instagram_needs_a_picture(social):
    connect(social, "instagram")
    response = make(social, "instagram")
    assert response.status_code == 409
    assert "picture or video is missing" in response.json()["detail"]


def test_a_second_click_makes_no_second_post(social, db):
    assert make(social).status_code == 201
    assert make(social).status_code == 409
    assert make(social, text="Something else").status_code == 201
    db.execute(update(Content).values(created_at=utc_now() - timedelta(hours=1)))
    db.commit()
    assert make(social).status_code == 201  # on purpose, later


def test_checking_saves_nothing(social, db, two_companies):
    db.add(BrandGuidelines(company_id=two_companies[0].id, banned_words=["cheap"]))
    db.commit()
    video = add_file(social, "bread.mp4", MP4).json()
    body = {
        "text": "Cheap bread " + "a" * 280,
        "platforms": ["x", "youtube", "linkedin"],
        "media_ids": [video["id"]],
        "own_texts": {"linkedin": "Good bread"},
    }
    found = social.post(f"{URL}/check", json=body).json()
    linkedin, x, youtube = found
    assert (linkedin["text"], linkedin["problems"]) == ("Good bread", [])
    assert linkedin["warnings"] == []
    assert (x["length"], x["limit"]) == (292, 280)
    assert "too long" in x["problems"][0] and "cheap" in x["warnings"][0]
    assert youtube["problems"] == ["The title is missing."]
    assert count(db, Topic) == 0


def test_an_idea_of_the_plan(editor, written, clock, db):
    connect(editor, "facebook")
    idea = written()
    chosen = {"id": idea["id"], "version": idea["version"]}
    assert make(editor, topic=chosen | {"version": 99}).status_code == 409
    [post] = make(editor, topic=chosen, at=LATER).json()
    assert post["topic_id"] == idea["id"]
    topic = editor.get(f"/api/topics/{idea['id']}").json()
    assert topic["status"] == "approved"
    assert topic["reviews"][0]["version"] == idea["version"]
    # The same platform cannot be made twice from one idea.
    chosen["version"] = topic["version"]
    response = make(editor, topic=chosen, text="Another")
    assert response.status_code == 409 and "Facebook" in response.json()["detail"]
    rejected = written(TopicStatus.REJECTED, day=3)
    chosen = {"id": rejected["id"], "version": rejected["version"]}
    assert make(editor, topic=chosen, text="Another").status_code == 409


def test_sample_ideas_do_not_count_with_the_real_ai(
    editor, written, clock, monkeypatch, db
):
    connect(editor, "facebook")
    idea = written()
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    chosen = {"id": idea["id"], "version": idea["version"]}
    response = make(editor, topic=chosen)
    assert response.status_code == 409 and "sample" in response.json()["detail"]
    assert count(db, Post) == 0


def test_a_post_from_my_topics(social, db, two_companies):
    add_competitor(db, two_companies[0])
    url = f"{SITE}/blog/diwali"
    idea = {"title": "Diwali boxes", "competitor_url": url}
    saved = social.post("/api/ideas/saved", json=idea).json()
    [post] = make(social, saved_idea_id=saved["id"]).json()
    topic = social.get(f"/api/topics/{post['topic_id']}").json()
    assert topic["title"] == "Diwali boxes"
    assert topic["evidence"] == [{"kind": "competitor", "label": "Delta", "url": url}]
    # It is used now, so it is not in the list any more.
    assert social.get("/api/ideas/saved").json() == []
    assert make(social, text="Other", saved_idea_id=saved["id"]).status_code == 404


def test_forgotten_files_are_removed(
    social, db, two_companies, sign_in, storage_dir
):
    old = add_file(social).json()
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    add_file(other)
    db.execute(update(Media).values(created_at=utc_now() - timedelta(days=2)))
    db.commit()
    new = add_file(social, "new.jpg").json()
    assert social.get(f"/api/media/{old['id']}/file").status_code == 404
    assert social.get(f"/api/media/{new['id']}/file").status_code == 200
    assert len(stored_files(storage_dir)) == 2  # the other company keeps its own


def test_used_files_are_never_forgotten(social, db):
    file = add_file(social).json()
    make(social, media_ids=[file["id"]], at=LATER)
    db.execute(update(Media).values(created_at=utc_now() - timedelta(days=2)))
    db.commit()
    add_file(social, "new.jpg")
    assert social.get(f"/api/media/{file['id']}/file").status_code == 200


def test_files_and_ideas_of_another_company(social, sign_in, two_companies, db):
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    connect(other, "facebook")
    file = add_file(social).json()
    body = {"text": "x", "platforms": ["facebook"], "media_ids": [file["id"]]}
    assert other.post(f"{URL}/check", json=body).status_code == 404
    assert make(other, media_ids=[file["id"]]).status_code == 404
    [post] = make(social).json()
    topic = social.get(f"/api/topics/{post['topic_id']}").json()
    chosen = {"id": topic["id"], "version": topic["version"]}
    assert make(other, "facebook", topic=chosen).status_code == 404


def test_the_viewer_cannot_post(sign_in, two_companies, clock):
    viewer = sign_in(Role.VIEWER, two_companies[0])
    assert make(viewer).status_code == 403
    assert add_file(viewer).status_code == 403


def test_a_disconnected_account_stops_it(social):
    version = accounts(social)["facebook"]["version"]
    disconnect(social, "facebook", version)
    response = make(social)
    assert response.status_code == 409 and "Connect" in response.json()["detail"]


def test_the_ai_cannot_rewrite_it_without_a_strategy(social):
    from app.topic_flow import ResearchFailed, collect_strategy

    with pytest.raises(ResearchFailed, match="without a strategy"):
        collect_strategy(None, None)
    [post] = make(social, at=LATER).json()
    content = social.get(f"/api/contents/{post['content_id']}").json()
    assert write_content_again(social, content, "Shorter").status_code == 409
