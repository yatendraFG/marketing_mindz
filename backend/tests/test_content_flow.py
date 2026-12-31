"""The workflow that writes content, and the worker that runs it."""

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

import worker
from app import ai, content_flow
from app.config import settings
from app.content_tasks import TASKS
from app.models import (
    BrandGuidelines,
    Content,
    ContentRewrite,
    ContentStatus,
    Platform,
    Product,
    Strategy,
    Topic,
    TopicPlan,
    TopicStatus,
)
from app.platforms import RULES, text_problems

# Two companies with a profile, research, a strategy and a topic plan.
from tests.test_topic_flow import FEBRUARY, waiting  # noqa: F401

P = Platform
S = ContentStatus


@pytest.fixture
def topics(test_engine, waiting):
    """An approved topic for each company, instead of the plans."""
    with Session(test_engine, expire_on_commit=False) as db:
        rows = [
            Topic(
                company_id=plan.company_id,
                added_by_id=plan.requested_by_id,
                strategy_id=plan.strategy_id,
                planned_on=FEBRUARY,
                kind="event",
                title=f"{word} topic",
                text="T",
                reasoning="R",
                is_sample=True,
                status=TopicStatus.APPROVED,
            )
            for plan, word in zip(waiting, ("Gamma", "Rival"), strict=True)
        ]
        db.add_all(rows)
        db.execute(delete(TopicPlan))
        db.commit()
    return rows


@pytest.fixture
def ask_for(test_engine):
    """Returns a function that lets content wait for the worker."""

    def create(topic, platform=P.LINKEDIN, **values):
        with Session(test_engine) as db:
            content = Content(
                company_id=topic.company_id,
                topic_id=topic.id,
                topic_version=1,
                platform=platform,
                requested_by_id=topic.added_by_id,
                **values,
            )
            db.add(content)
            db.commit()
            return content.id

    return create


@pytest.fixture
def ask_again(test_engine):
    """Returns a function that does the same with a request for changes."""

    def create(content_id, comment="Shorter"):
        with Session(test_engine) as db:
            content = db.get(Content, content_id)
            db.add(
                ContentRewrite(
                    company_id=content.company_id,
                    content_id=content_id,
                    content_version=content.version,
                    comment=comment,
                    is_sample=content.is_sample,
                    user_id=content.requested_by_id,
                )
            )
            content.status = S.WAITING
            db.commit()

    return create


@pytest.fixture
def same_program(test_engine, monkeypatch):
    """Runs the workflow inside the test, so that parts can be replaced."""
    monkeypatch.setattr(
        worker, "run_content", lambda *args: content_flow.answer(test_engine, *args)
    )


@pytest.fixture
def read(test_engine):
    def one(content_id):
        with Session(test_engine, expire_on_commit=False) as db:
            return db.get(Content, content_id)

    return one


def text(caption="Text", **values):
    return {
        "caption": caption,
        "call_to_action": "Order",
        "hashtags": ["bread"],
        "image_prompt": "I",
        "video_prompt": "V",
    } | values


def answers(monkeypatch, *replies):
    """The AI gives these texts, one after the other. None has the wrong shape."""
    told, replies = [], list(replies)

    def ask(task, facts):
        told.append(facts)
        answer = task.answer.model_validate(replies.pop(0) or {})
        return ai.Result(answer, "test-model", is_sample=False)

    monkeypatch.setattr(ai, "ask", ask)
    return told


# The questions


@pytest.mark.parametrize("platform", P)
def test_the_question_for_each_platform(platform):
    task, rules = TASKS[platform], RULES[platform]
    assert set(task.answer.model_fields) == set(rules.fields)
    assert f"at most {rules.limit} " in task.instructions
    sample = Content(**ai.ask(task, {}).answer.model_dump())
    assert text_problems(platform, sample) == []
    assert "sample" in getattr(sample, rules.main).lower()


def test_hashtags_are_cleaned():
    task = TASKS[P.LINKEDIN]
    names = ["#Fresh Bread", "bread", "BREAD", "#", "ताज़ा रोटी"]
    answer = task.answer(**text(hashtags=names))
    assert answer.hashtags == ["FreshBread", "bread", "ताज़ारोटी"]
    with pytest.raises(ValidationError):
        task.answer(**text(caption=" "))


# The worker


def test_the_real_program_saves_samples(
    test_engine, topics, ask_for, ask_again, read, monkeypatch
):
    monkeypatch.setenv("DB_NAME", test_engine.url.database)
    monkeypatch.setenv("AI_MODE", "mock")
    video, other = ask_for(topics[0], P.YOUTUBE), ask_for(topics[1], P.X)
    worker.do_waiting_work()
    first = read(video)
    assert (first.status, first.error) == (S.DRAFT, None)
    assert (first.model, first.is_sample) == ("mock", True)
    assert "not real content" in first.description
    assert first.title and first.video_prompt and first.hashtags
    assert first.caption is None and first.image_prompt is None  # not for YouTube
    second = read(other)
    assert (second.status, second.company_id) == (S.DRAFT, topics[1].company_id)
    assert second.caption and second.title is None

    ask_again(video)
    worker.do_waiting_work()
    after = read(video)
    assert after.status is S.DRAFT and "written again" in after.description
    assert after.version > first.version
    assert read(other).version == second.version


def test_what_the_ai_is_told(
    test_engine, topics, ask_for, ask_again, read, same_program, monkeypatch
):
    with Session(test_engine) as db:
        company_id = topics[0].company_id
        db.execute(
            delete(BrandGuidelines).where(BrandGuidelines.company_id == company_id)
        )
        db.add(BrandGuidelines(company_id=company_id, voice="Warm"))
        db.commit()
    told = answers(monkeypatch, text("Old"), text(), text("New"))
    mine, _ = ask_for(topics[0]), ask_for(topics[1])
    worker.do_waiting_work()
    first, second = told
    assert first["company"] == "Gamma Bakery" and first["platform"] == "linkedin"
    assert first["topic"]["title"] == "Gamma topic"
    assert first["strategy"]["title"] == "Gamma plan"
    assert first["brand"]["voice"] == "Warm"
    assert "previous_content" not in first and "requested_changes" not in first
    assert "Rival" not in str(first) and "Gamma" not in str(second)

    ask_again(mine, "Earlier")
    ask_again(mine, "Add prices")
    worker.do_waiting_work()
    assert told[2]["requested_changes"] == "Add prices"
    assert told[2]["previous_content"] == text("Old")
    saved = read(mine)
    assert (saved.caption, saved.model, saved.is_sample) == ("New", "test-model", False)


def test_too_long_text_is_asked_for_once_more(
    topics, ask_for, read, same_program, monkeypatch
):
    told = answers(monkeypatch, text("a" * 300), text("Short"))
    content_id = ask_for(topics[0], P.X)
    worker.do_waiting_work()
    assert "too long" in told[1]["problems"][0]
    assert "problems" not in told[0]
    assert read(content_id).caption == "Short"


@pytest.mark.parametrize("last", [text("b" * 300), None])
def test_a_draft_with_problems_is_better_than_nothing(
    topics, ask_for, read, same_program, monkeypatch, last
):
    answers(monkeypatch, text("a" * 300), last)
    content_id = ask_for(topics[0], P.X)
    worker.do_waiting_work()
    saved = read(content_id)
    assert (saved.status, saved.error) == (S.DRAFT, None)
    assert saved.caption == ("b" if last else "a") * 300
    assert text_problems(P.X, saved) != []


def test_banned_words_are_asked_to_be_removed(
    test_engine, topics, ask_for, read, same_program, monkeypatch
):
    with Session(test_engine) as db:
        company_id = topics[0].company_id
        db.execute(
            delete(BrandGuidelines).where(BrandGuidelines.company_id == company_id)
        )
        db.add(BrandGuidelines(company_id=company_id, banned_words=["cheap"]))
        db.commit()
    told = answers(monkeypatch, text("Cheap bread"), text("Good bread"))
    content_id = ask_for(topics[0])
    worker.do_waiting_work()
    assert "banned word" in told[1]["problems"][0]
    assert read(content_id).caption == "Good bread"


# Problems


def test_no_usable_answer(topics, ask_for, ask_again, read, same_program, monkeypatch):
    answers(monkeypatch, None, None, text("Old"), None, None)
    failed, good = ask_for(topics[0]), ask_for(topics[0], P.FACEBOOK)
    worker.do_waiting_work()
    assert read(failed).status is S.FAILED
    assert "no usable answer" in read(failed).error
    # When there is a text already, it stays.
    ask_again(good)
    worker.do_waiting_work()
    saved = read(good)
    assert (saved.status, saved.caption) == (S.DRAFT, "Old")
    assert "no usable answer" in saved.error


def test_the_topic_must_still_be_approved(
    test_engine, topics, ask_for, read, same_program
):
    changed, incomplete = ask_for(topics[0]), ask_for(topics[1])
    with test_engine.begin() as connection:
        connection.execute(
            update(Topic)
            .where(Topic.id == topics[0].id)
            .values(status=TopicStatus.IN_REVIEW)
        )
        connection.execute(
            delete(Product).where(Product.company_id == topics[1].company_id)
        )
    worker.do_waiting_work()
    assert "not approved any more" in read(changed).error
    assert "not complete any more" in read(incomplete).error


def test_the_version_of_the_topic_is_kept(
    test_engine, topics, ask_for, read, same_program, monkeypatch
):
    """Also when somebody edits the topic while the AI is thinking."""
    real = ai.ask

    def ask(task, facts):
        with test_engine.begin() as connection:
            connection.execute(update(Topic).values(version=6))
        return real(task, facts)

    with test_engine.begin() as connection:
        connection.execute(update(Topic).values(version=5))
    content_id = ask_for(topics[0])
    monkeypatch.setattr(ai, "ask", ask)
    worker.do_waiting_work()
    assert read(content_id).topic_version == 5


def test_samples_are_not_used_with_the_real_ai(
    test_engine, topics, ask_for, read, same_program, monkeypatch
):
    ids = [ask_for(topic) for topic in topics]
    with test_engine.begin() as connection:
        for model, row_id in (
            (Topic, topics[1].id),
            (Strategy, topics[1].strategy_id),
        ):
            connection.execute(
                update(model).where(model.id == row_id).values(is_sample=False)
            )
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    worker.do_waiting_work()
    assert "only a sample" in read(ids[0]).error
    assert "not connected yet" in read(ids[1]).error


def test_a_slow_program_is_explained(topics, ask_for, read, monkeypatch):
    monkeypatch.setattr(worker, "SECONDS_PER_CONTENT", 0.01)
    content_id = ask_for(topics[0])
    worker.do_waiting_work()
    saved = read(content_id)
    assert saved.status is S.FAILED and "too long" in saved.error


def test_work_left_behind_by_a_crash_is_done_again(topics, ask_for, read, same_program):
    content_id = ask_for(topics[0], status=S.WRITING)
    worker.do_waiting_work()
    assert read(content_id).status is S.DRAFT


def test_a_late_answer_is_not_saved(
    test_engine, topics, ask_for, read, same_program, monkeypatch
):
    real = ai.ask

    def ask(task, facts):
        with test_engine.begin() as connection:
            connection.execute(update(Content).values(status=S.FAILED))
        return real(task, facts)

    monkeypatch.setattr(ai, "ask", ask)
    content_id = ask_for(topics[0])
    worker.do_waiting_work()
    assert read(content_id).caption is None


def test_removed_or_another_companys_content(test_engine, topics, ask_for):
    content_id = ask_for(topics[0])
    for args in ((content_id, topics[1].company_id), (0, topics[0].company_id)):
        with pytest.raises(content_flow.ResearchFailed, match="removed"):
            content_flow.write(test_engine, *args)
    with Session(test_engine) as db:
        assert db.scalars(select(Content.status)).all() == [S.WAITING]
