"""Analytics and the dashboard."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.analytics import OFFERED
from app.models import Metric, Platform, Post, PostMetric, Role, utc_now
from tests.test_contents_api import draft, send, topic  # noqa: F401
from tests.test_publishing import (  # noqa: F401
    LATER,
    account,
    approved,
    connect,
    schedule,
)
from tests.test_topics import new_topic
from tests.test_topics_api import editor, fixed_day, written  # noqa: F401


def read(client, days=30):
    response = client.get("/api/analytics", params={"days": days})
    assert response.status_code == 200, response.json()
    return response.json()


def row_of(client, platform="linkedin", days=30):
    rows = read(client, days)["platforms"]
    return next(row for row in rows if row["platform"] == platform)


def overview(client):
    response = client.get("/api/dashboard")
    assert response.status_code == 200, response.json()
    return response.json()


@pytest.fixture
def published(editor, account, approved, db):
    """Returns a function that makes a post which is published already."""

    def create(is_mock=True, days_ago=1, platform="linkedin", **numbers):
        if platform != "linkedin":
            connect(editor, platform)
        post = schedule(editor, approved(platform), None).json()
        values = {
            "status": "published",
            "is_mock": is_mock,
            "published_at": utc_now() - timedelta(days=days_ago),
        }
        db.execute(update(Post).where(Post.id == post["id"]).values(values))
        company_id = db.scalar(select(Post.company_id).where(Post.id == post["id"]))
        for name, value in numbers.items():
            db.add(
                PostMetric(
                    company_id=company_id,
                    post_id=post["id"],
                    metric=Metric(name),
                    value=value,
                )
            )
        db.commit()
        return post

    return create


# Analytics


def test_nothing_was_published(editor):
    answer = read(editor)
    assert answer["posts"] == []
    assert [row["platform"] for row in answer["platforms"]] == list(Platform)
    for row in answer["platforms"]:
        assert (row["posts"], row["mock_posts"], row["numbers"]) == (0, 0, {})
        assert row["is_connected"] is False


def test_a_mock_has_no_numbers(editor, published):
    # Even if some were stored by mistake.
    published(is_mock=True, views=1000)
    row = row_of(editor)
    assert (row["posts"], row["mock_posts"], row["measured_posts"]) == (0, 1, 0)
    assert row["numbers"] == {}
    assert row["is_connected"] and row["is_mock"]
    [post] = read(editor)["posts"]
    assert post["post"]["is_mock"] and post["numbers"] == {}
    assert post["measured_at"] is None


def test_real_numbers_and_missing_ones(editor, published):
    published(is_mock=False, views=120, likes=0)
    row = row_of(editor)
    assert (row["posts"], row["mock_posts"], row["measured_posts"]) == (1, 0, 1)
    # Zero is a number. What is not known is left out.
    assert row["numbers"] == {"views": 120, "likes": 0}
    assert row["not_offered"] == ["saves"]
    [post] = read(editor)["posts"]
    assert post["numbers"] == {"views": 120, "likes": 0}
    assert post["measured_at"]


def test_a_real_post_without_numbers_yet(editor, published):
    published(is_mock=False)
    row = row_of(editor)
    assert (row["posts"], row["measured_posts"], row["numbers"]) == (1, 0, {})


@pytest.mark.parametrize(("days_ago", "found"), [(29, 30), (31, 90), (100, 365)])
def test_the_period(editor, published, days_ago, found):
    published(is_mock=False, days_ago=days_ago, views=5)
    for days in (30, 90, 365):
        expected = 1 if days >= found else 0
        assert row_of(editor, days=days)["posts"] == expected
        assert len(read(editor, days)["posts"]) == expected
        assert row_of(editor, days=days)["numbers"] == ({"views": 5} if expected else {})


def test_other_periods_are_refused(editor):
    assert editor.get("/api/analytics", params={"days": 31}).status_code == 422


def test_every_platform_says_what_it_offers():
    assert set(OFFERED) == set(Platform)


# Dashboard


def test_an_empty_dashboard(sign_in, two_companies):
    answer = overview(sign_in(Role.COMPANY_ADMIN, two_companies[0]))
    assert answer["to_decide"] == [] and answer["market"] is None
    assert answer["strategy"] is None and answer["topics"] == {}
    assert answer["next_posts"] == answer["last_posts"] == []
    counts = ("competitors", "accounts", "scheduled", "published", "published_mock")
    assert [answer[name] for name in counts] == [0] * 5


def test_the_dashboard_counts(editor, account, approved, published):
    content = approved("x")
    answer = overview(editor)
    assert answer["strategy"]["title"]
    assert (answer["accounts"], answer["contents_to_schedule"]) == (1, 1)
    connect(editor, "x")
    assert schedule(editor, content).status_code == 201
    published()
    answer = overview(editor)
    assert (answer["accounts"], answer["contents_to_schedule"]) == (2, 0)
    assert (answer["scheduled"], answer["published"]) == (1, 0)
    assert answer["published_mock"] == 1
    assert [post["platform"] for post in answer["next_posts"]] == ["x"]
    assert [post["platform"] for post in answer["last_posts"]] == ["linkedin"]


def test_what_waits_for_a_decision(editor, draft, topic, db, sign_in, two_companies):
    send(editor, draft("linkedin"))
    db.add(new_topic(two_companies[0].id, editor.user_id, editor.strategy_id))
    db.commit()
    waiting = {row["kind"]: row for row in overview(editor)["to_decide"]}
    assert waiting["contents_in_review"]["count"] == 1
    assert waiting["contents_in_review"]["day"] == topic["planned_on"]
    assert waiting["topics_in_review"]["count"] == 1
    # A Viewer decides nothing, but still sees the overview.
    answer = overview(sign_in(Role.VIEWER, two_companies[0]))
    assert answer["to_decide"] == [] and answer["strategy"]


def test_posts_that_need_a_decision(editor, account, approved, db):
    post = schedule(editor, approved(), LATER).json()
    db.execute(update(Post).where(Post.id == post["id"]).values(status="missed"))
    db.commit()
    [row] = overview(editor)["to_decide"]
    assert (row["kind"], row["count"]) == ("posts_missed", 1)


# Access


@pytest.mark.parametrize("path", ["/api/analytics", "/api/dashboard"])
def test_who_may_read(sign_in, two_companies, path):
    for role in Role:
        assert sign_in(role, two_companies[0]).get(path).status_code == 200


@pytest.mark.parametrize("path", ["/api/analytics", "/api/dashboard"])
def test_another_company_sees_nothing(
    sign_in, two_companies, editor, approved, published, path
):
    published(is_mock=False, views=777)
    approved("x")
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    before = other.get(path)
    assert before.status_code == 200
    assert "777" not in before.text
    if path == "/api/dashboard":
        answer = before.json()
        assert (answer["published"], answer["accounts"]) == (0, 0)
        assert (answer["contents_to_schedule"], answer["topics"]) == (0, {})
        assert answer["last_posts"] == [] and answer["strategy"] is None
    else:
        assert before.json()["posts"] == []
        assert all(row["posts"] == 0 for row in before.json()["platforms"])


def test_the_status_of_posts(editor, account, published, approved, db):
    published(is_mock=True)
    published(is_mock=False, platform="x")
    published(is_mock=False, days_ago=40, platform="facebook")
    db.execute(update(Post).where(Post.is_mock).values(status="missed"))
    db.commit()
    found = {row["status"]: row for row in read(editor)["statuses"]}
    assert list(found) == ["scheduled", "published", "failed", "missed", "cancelled"]
    assert (found["published"]["real"], found["published"]["mock"]) == (1, 0)
    assert (found["missed"]["real"], found["missed"]["mock"]) == (0, 1)
    assert found["scheduled"] == {"status": "scheduled", "real": 0, "mock": 0}
