"""What the AI says about a company is compared with the company's own facts."""

import pytest

import worker
from app import ai, claims
from app.config import settings
from app.models import ContentStatus, TopicStatus
from tests import test_content_flow as content_tests
from tests import test_topic_flow as topic_tests
from tests.test_content_flow import ask_for, read, text, topics  # noqa: F401
from tests.test_topic_flow import full, saved, topic, waiting  # noqa: F401

# Each of them makes one of the two programs run inside the test.
content_program = content_tests.same_program
topic_program = topic_tests.same_program


@pytest.fixture
def checker(monkeypatch):
    """Finds these statements, one list after the other. None: it cannot be asked."""
    asked, replies = [], []

    def check(facts, texts):
        asked.append((facts, texts))
        reply = replies.pop(0)
        return claims.Checked(reply or {}, reply is not None)

    monkeypatch.setattr(claims, "check", check)
    return asked, replies


def reply_with(monkeypatch, answer):
    asked = []

    def ask(task, facts, seconds):
        asked.append(facts)
        if isinstance(answer, Exception):
            raise answer
        return ai.Result(claims.ClaimsAnswer.model_validate(answer), "m", False)

    monkeypatch.setattr(settings, "ai_mode", "gemini")
    monkeypatch.setattr(ai, "ask", ask)
    return asked


def test_only_the_companys_own_facts_count(monkeypatch):
    found = [
        {"text_id": "a", "statement": "We are certified"},
        {"text_id": "unknown", "statement": "We won"},
        {"text_id": "b", "statement": "Hello", "is_supported": True},
    ]
    asked = reply_with(monkeypatch, {"unsupported": found})
    facts = {"about": "A bakery", "market_findings": ["Hygiene"], "strategy": {"a": 1}}
    checked = claims.check(facts, {"a": "We are certified.", "b": "Hello"})
    assert checked == ({"a": ["We are certified"]}, True)
    assert asked[0]["facts"] == {"about": "A bakery"}


def test_when_the_ai_cannot_be_asked(monkeypatch):
    reply_with(monkeypatch, ai.AiUnavailable("busy"))
    assert claims.check({}, {"a": "Text"}) == ({}, False)


def test_samples_are_not_checked(monkeypatch):
    asked = reply_with(monkeypatch, {"unsupported": []})
    monkeypatch.setattr(settings, "ai_mode", "mock")
    assert claims.check({}, {"a": "Text"}) == ({}, True) and not asked


def test_a_long_note_fits_in_the_database():
    text = claims.note(["a" * 300, "b" * 300])
    assert len(text) == claims.MAX_NOTE and claims.is_note(text)
    assert claims.is_note(claims.NOT_CHECKED) and not claims.is_note(None)


def test_content_is_written_again(
    topics, ask_for, read, content_program, checker, monkeypatch  # noqa: F811
):
    asked, replies = checker
    replies += [{"post": ["We are certified"]}, {}]
    told = content_tests.answers(monkeypatch, text("We are certified"), text("Good"))
    content_id = ask_for(topics[0])
    worker.do_waiting_work()
    assert "We are certified" in told[1]["problems"][0]
    assert (read(content_id).caption, read(content_id).error) == ("Good", None)
    assert "I" not in asked[0][1]["post"].split()  # not the prompt for the picture


@pytest.mark.parametrize("second", [{"post": ["We won"]}, None])
def test_what_is_left_is_shown(
    topics, ask_for, read, content_program, checker, monkeypatch, second  # noqa: F811
):
    checker[1].extend([{"post": ["We won"]}, second])
    content_tests.answers(monkeypatch, text("We won"), text("We won"))
    content_id = ask_for(topics[0])
    worker.do_waiting_work()
    saved = read(content_id)
    assert saved.status is ContentStatus.DRAFT
    assert saved.error == (claims.note(["We won"]) if second else claims.NOT_CHECKED)


def test_topics_with_such_statements_are_left_out(
    waiting, saved, topic_program, checker, monkeypatch  # noqa: F811
):
    won = {"0": ["We won"]}
    checker[1].extend([won, won, {}])
    told = topic_tests.answers(monkeypatch, full(), full(), full())
    worker.do_waiting_work()
    plans, topics = saved()
    assert plans[0].error.startswith("Only 7 of 8") and "does not say" in plans[0].error
    assert plans[1].error is None
    assert "We won" in told[1]["problems"][0] and "problems" not in told[2]
    titles = [one.title for one in topics if one.plan_id == plans[0].id]
    assert len(titles) == 7 and "Topic 1" not in titles


def test_one_topic_that_claims_something_stays_with_the_people(
    test_engine, waiting, saved, topic_program, checker, monkeypatch  # noqa: F811
):
    won = {"0": ["We won"]}
    checker[1].extend([{}, {}, won, won])
    new = topic(1, "We won")
    topic_tests.answers(monkeypatch, full(), full(), new, new)
    worker.do_waiting_work()
    topic_id = topic_tests.again(test_engine, waiting[0])
    worker.do_waiting_work()
    changed = next(one for one in saved()[1] if one.id == topic_id)
    assert changed.status is TopicStatus.REVISION_REQUESTED
    assert "your information does not say" in changed.error.replace("\n", " ")
    assert checker[0][2][0]["said_by_a_person"] == ["Add prices"]
