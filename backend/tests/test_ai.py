import os
import re

import pytest
from pydantic import BaseModel, ValidationError

from app import ai, research_tasks
from app.config import Settings, settings

TASKS = [
    research_tasks.market_research,
    research_tasks.competitor_research,
    research_tasks.suggest_competitors,
]
FACTS = {
    "company": "Gamma Bakery",
    "industry": "Baking",
    "competitor": "Delta Bread",
}


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.name)
@pytest.mark.parametrize("facts", [FACTS, {}, dict.fromkeys(FACTS, "long  " * 2000)])
def test_the_mock_answers_every_task_and_says_that_it_is_a_sample(task, facts):
    result = ai.ask(task, facts)
    assert isinstance(result.answer, task.answer)
    assert (result.model, result.is_sample) == ("mock", True)


def test_samples_cannot_be_taken_for_real():
    for task in TASKS[:2]:
        for finding in ai.ask(task, FACTS).answer.findings:
            assert finding.title.startswith("Sample")
            assert "not real research" in finding.summary
            assert finding.relevance.startswith("Sample")
            # No made-up sources, dates or numbers.
            assert (finding.source_name, finding.source_url) == (None, None)
            assert finding.published_on is None
            text = finding.title + finding.summary + finding.relevance
            assert not re.search(r"\d|https?:", text)
    for competitor in ai.ask(TASKS[2], FACTS).answer.competitors:
        assert competitor.name.startswith("Sample")
        assert competitor.website is None
        assert "not a real company" in competitor.reason


def test_samples_cover_every_category_and_name_the_subject():
    market, competitor = (ai.ask(task, FACTS).answer.findings for task in TASKS[:2])
    assert tuple(f.category for f in market) == research_tasks.MARKET
    assert tuple(f.category for f in competitor) == research_tasks.COMPETITOR
    assert all("Baking" in f.summary and "Gamma" in f.relevance for f in market)
    assert all("Delta Bread" in f.summary for f in competitor)


def test_answers_in_the_wrong_shape_are_refused():
    class Other(BaseModel):
        text: str

    broken = TASKS[0]._replace(sample=lambda facts: Other(text="Hello"))
    with pytest.raises(ValidationError):
        ai.ask(broken, FACTS)
    # A competitor's category has no place in market research.
    mixed = TASKS[0]._replace(sample=TASKS[1].sample)
    with pytest.raises(ValidationError, match="not asked for"):
        ai.ask(mixed, FACTS)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///C:/x", "x.example"])
def test_sources_must_be_web_addresses(url):
    finding = ai.ask(TASKS[0], FACTS).answer.findings[0].model_dump()
    with pytest.raises(ValidationError):
        research_tasks.Finding(**finding | {"source_url": url})


def test_the_real_ai_is_refused_until_it_is_built(monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    with pytest.raises(ai.AiUnavailable, match="not connected"):
        ai.ask(TASKS[0], FACTS)


def test_a_wrong_ai_mode_stops_the_start():
    with pytest.raises(ValidationError):
        Settings(ai_mode="paid")


def test_nothing_is_sent_to_the_service_of_langchain():
    from langsmith import utils

    assert os.environ["LANGSMITH_TRACING"] == "false"
    utils.get_env_var.cache_clear()
    assert not utils.tracing_is_enabled()
