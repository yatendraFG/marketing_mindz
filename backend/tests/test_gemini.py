"""The real AI and internet search. Every answer here comes from this file: no
test ever asks Google or Tavily."""

import json
from datetime import date

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app import ai, claims, gemini, research_flow, web_search
from app.config import settings
from app.content_tasks import TASKS as CONTENT_TASKS
from app.drafts import post_titles, quick_post
from app.models import ResearchKind
from app.research_tasks import (
    NO_CLAIMS,
    Finding,
    SuggestedCompetitor,
    competitor_research,
    market_research,
    suggest_competitors,
)
from app.strategy_tasks import marketing_strategy
from app.topic_tasks import monthly_topics, topic_again
from tests.test_drafts import bakery, write  # noqa: F401
from tests.test_ideas import fixed_day  # noqa: F401
from tests.test_publishing import clock  # noqa: F401
from tests.test_quick_posts import social  # noqa: F401

POST = {"title": "Fresh rye", "text": "We bake it. Come by.", "hashtags": ["#Rye"]}


@pytest.fixture
def web(monkeypatch):
    """Answers in turn with (status, body), and keeps what was sent."""

    class Web:
        answers, sent, pauses = [], [], []

        def post(self, url, json, headers, timeout):
            self.sent.append((url, json, headers))
            status, body = self.answers.pop(0)
            if status == "slow":
                raise httpx.ReadTimeout("the-secret")
            if status is None:
                raise httpx.ConnectError("offline: the-secret")
            return httpx.Response(status, json=body)

    web = Web()
    web.answers, web.sent, web.pauses = [], [], []
    monkeypatch.setattr(httpx, "post", web.post)
    monkeypatch.setattr(gemini.time, "sleep", web.pauses.append)
    monkeypatch.setattr(settings, "ai_mode", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("the-secret"))
    monkeypatch.setattr(settings, "tavily_api_key", SecretStr("the-secret"))
    return web


def says(answer):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    steps = [
        {"type": "thought", "content": [{"type": "text", "text": "Hm"}]},
        {"type": "model_output", "content": [{"type": "text", "text": text}]},
    ]
    return 200, {"status": "completed", "steps": steps}


# The same question, but not marked as a simple one.
USUAL = quick_post._replace(is_simple=False)


def test_a_simple_question_goes_to_the_quick_model_first(web):
    web.answers = [(429, {}), says(POST)]
    ai.ask(quick_post, {"topic": "Rye"})
    asked = [sent["model"] for _, sent, _ in web.sent]
    assert asked == [gemini.QUICK_MODEL, gemini.OTHER_MODELS[0]]


def test_an_answer_of_gemini(web):
    web.answers = [says(POST)]
    result = ai.ask(USUAL, {"topic": "Rye"})
    assert (result.model, result.is_sample) == (settings.gemini_model, False)
    assert result.answer.hashtags == ["Rye"]
    [(url, sent, headers)] = web.sent
    assert headers["x-goog-api-key"] == "the-secret" and "the-secret" not in url
    assert json.loads(sent["input"]) == {"topic": "Rye"}
    assert sent["store"] is False and "Today is" in sent["system_instruction"]


@pytest.mark.parametrize("text", ["", "{", '{"title": "No text"}'])
def test_an_unusable_answer(web, text):
    web.answers = [says(text)]
    with pytest.raises(ValidationError):
        ai.ask(quick_post, {})


@pytest.mark.parametrize(
    ("status", "code", "words"),
    [
        (401, "authentication", "does not accept the API key"),
        (403, "permission_denied", "does not accept the API key"),
        (404, "model_not_found", "GEMINI_MODEL"),
        (400, "invalid_request", "error 400 invalid_request"),
    ],
)
def test_problems_that_do_not_go_away(web, status, code, words):
    web.answers = [(status, {"error": {"code": code, "message": "the-secret"}})]
    with pytest.raises(ai.AiUnavailable, match=words) as problem:
        ai.ask(USUAL, {})
    assert "the-secret" not in str(problem.value)
    assert web.pauses == []


def test_temporary_problems_are_tried_again(web):
    web.answers = [(429, {}), (None, None), says(POST)]
    result = ai.ask(USUAL, {})
    assert result.answer.title == "Fresh rye"
    asked = [sent["model"] for _, sent, _ in web.sent]
    assert asked == [settings.gemini_model, *gemini.OTHER_MODELS[:2]]
    assert result.model == asked[-1]  # who really wrote it
    assert web.pauses == []
    # Only when all of them are busy, it waits.
    web.answers = [(503, {})] * 4 + [says(POST)]
    assert ai.ask(USUAL, {}).model == settings.gemini_model
    assert len(web.pauses) == 1


def test_a_model_that_hangs(web):
    web.answers = [("slow", None), says(POST)]
    assert ai.ask(USUAL, {}).model == gemini.OTHER_MODELS[0]
    web.answers = [("slow", None)] * 40
    with pytest.raises(ai.AiUnavailable, match="has a problem"):
        ai.ask(USUAL, {}, 20)


@pytest.mark.parametrize(
    "task",
    [marketing_strategy, monthly_topics, topic_again, quick_post, post_titles, *CONTENT_TASKS.values()],
    ids=lambda task: task.name,
)
def test_what_is_written_for_the_company_claims_nothing(task):
    assert NO_CLAIMS in task.instructions


def test_the_free_limit(web):
    web.answers = [(429, {"error": {"code": "quota_exceeded"}})] * 40
    with pytest.raises(ai.AiUnavailable, match="free limit"):
        ai.ask(quick_post, {}, 20)


def test_without_a_key(web, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(""))
    with pytest.raises(ai.AiUnavailable, match="GEMINI_API_KEY"):
        ai.ask(quick_post, {})
    assert web.sent == []


@pytest.mark.parametrize(
    "task",
    [
        market_research,
        competitor_research,
        suggest_competitors,
        marketing_strategy,
        monthly_topics,
        topic_again,
        quick_post,
        post_titles,
        *CONTENT_TASKS.values(),
    ],
    ids=lambda task: task.name,
)
def test_every_shape_is_one_that_gemini_knows(task):
    def check(node):
        assert set(node) <= gemini._KEYWORDS
        # Words next to "type" are ignored for anyOf.
        assert not ("anyOf" in node and "type" in node)
        for value in (*node.get("properties", {}).values(), *node.get("anyOf", [])):
            check(value)
        if "items" in node:
            check(node["items"])

    schema = gemini.simple_schema(task.answer)
    check(schema)
    assert schema["type"] == "object" and schema["properties"]
    assert len(json.dumps(schema)) < 10_000


# The internet search

FACTS = {
    "company": "Gamma",
    "about": "Our secret plan",
    "industry": "Baking",
    "category": None,
    "location": "Pune",
    "period": "month",
    "products": [{"name": "Rye"}],
    "documents": [{"text": "private"}],
    "objectives": ["private"],
    "competitor": "Delta",
}
TODAY = date(2027, 1, 20)


@pytest.mark.parametrize(("kind", "credits"), [("market", 5), ("competitor", 3), ("suggestions", 2)])
def test_a_search_never_has_private_facts(kind, credits):
    searches = web_search.searches_for(ResearchKind(kind), FACTS, TODAY)
    assert len(searches) == credits
    text = " ".join(search.query for search in searches)
    assert "private" not in text and "secret" not in text and "Gamma" not in text
    if kind == "market":
        assert "January 2027 February 2027" in text
        assert searches[1].since == date(2026, 12, 21)


def page(url="https://news.example/bread", **values):
    return {
        "url": url,
        "title": "Rye is back",
        "content": "Delta Bakes opens a shop. See deltabakes.example",
        "published_date": "Tue, 12 Jan 2027 17:00:00 GMT",
    } | values


def test_found_pages(web):
    results = [page(), page(), page("ftp://x"), page("https://b.example", published_date=None)]
    web.answers = [(200, {"results": results}), (200, {"results": []})]
    first, second = web_search.find(ResearchKind.SUGGESTIONS, FACTS, TODAY)
    assert (first["url"], first["published_on"]) == (page()["url"], "2027-01-12")
    assert second["published_on"] is None
    assert web.sent[0][2] == {"Authorization": "Bearer the-secret"}


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        ((401, {}), "TAVILY_API_KEY"),
        ((432, {}), "used up"),
        ((429, {}), "try again later"),
        ((None, None), "try again later"),
        ((200, {"wrong": 1}), "try again later"),
    ],
)
def test_a_search_that_fails(web, answer, words):
    web.answers = [answer] * 2
    with pytest.raises(web_search.SearchFailed, match=words):
        web_search.find(ResearchKind.SUGGESTIONS, FACTS, TODAY)


def finding(url, **values):
    return Finding(
        category="trend", title="T", summary="S", relevance="R", source_url=url, **values
    )


def test_only_sources_that_were_found_count():
    facts = {
        "web_pages": [{"url": "https://a.example/x/", "published_on": "2027-01-12"}],
        "competitor_pages": [{"location": "https://delta.example/", "text": ""}],
    }
    found = research_flow.with_known_source(
        [
            finding("https://a.example/x", published_on="2020-01-01"),
            finding("https://delta.example", published_on="2020-01-01"),
            finding("https://made.up.example/"),
            finding(None, source_name="The Times"),
        ],
        facts,
    )
    assert [(one.source_url, one.published_on) for one in found] == [
        ("https://a.example/x/", date(2027, 1, 12)),
        ("https://delta.example/", None),
    ]
    assert found[0].source_name == "a.example"


def test_only_competitors_that_were_found_count():
    facts = {"web_pages": [{"url": "https://n.example", "title": "", "text": page()["content"]}]}
    named = research_flow.really_named(
        [
            SuggestedCompetitor(name="Delta Bakes", website="https://www.deltabakes.example/", reason="R"),
            SuggestedCompetitor(name="delta bakes", website="https://made.up", reason="R"),
            SuggestedCompetitor(name="Made Up", reason="R"),
        ],
        facts,
    )
    assert [one.website for one in named] == ["https://www.deltabakes.example/", None]


# Ready posts


def test_the_ai_writes_a_ready_post(web, social, bakery):  # noqa: F811
    web.answers = [says(POST), says({"unsupported": []})]
    draft = write(social, title="Rye").json()
    assert draft["is_by_ai"] and draft["text"] == POST["text"]
    assert (draft["title"], draft["hashtags"]) == ("Fresh rye", ["Rye"])
    facts = json.loads(web.sent[0][1]["input"])
    assert facts["industry"] == "Food" and "Rye bread" in facts["products"]


def test_the_ai_gives_titles_and_writes_the_chosen_one(web, social, bakery):  # noqa: F811
    web.answers = [says({"titles": ["Why rye?", "why rye?", "At seven", "x" * 120]})]
    found = social.post("/api/quick-posts/titles", json={"title": "Rye"}).json()
    assert found == {"titles": ["Why rye?", "At seven"], "is_by_ai": True, "note": None}
    web.answers = [says(POST), says({"unsupported": []})]
    draft = write(social, title="Rye", post_title="Why rye?").json()
    assert (draft["title"], draft["text"]) == ("Why rye?", POST["text"])
    web.answers = [(401, {})]
    found = social.post("/api/quick-posts/titles", json={"title": "Rye"}).json()
    assert not found["is_by_ai"] and "Without AI" in found["note"]


@pytest.mark.parametrize("answer", [(401, {}), says("{")])
def test_a_post_without_the_ai_when_it_fails(web, social, bakery, answer):  # noqa: F811
    web.answers = [answer]
    draft = write(social, title="Rye").json()
    assert not draft["is_by_ai"] and "We bake every morning" in draft["text"]
    assert "Written without AI" in draft["notes"][-1]


@pytest.mark.parametrize(
    "answer, words",
    [
        (says({"unsupported": [{"text_id": "post", "statement": "We bake it"}]}), "“We bake it”"),
        ((401, {}), claims.NOT_CHECKED),
    ],
)
def test_a_ready_post_is_compared_with_the_facts(  # noqa: F811
    web, social, bakery, answer, words
):
    web.answers = [says(POST), answer]
    draft = write(social, title="Rye").json()
    assert draft["is_by_ai"] and words in draft["notes"][-1]
    asked = json.loads(web.sent[1][1]["input"])
    assert asked["texts"][0]["text"].startswith("Fresh rye")
    assert asked["facts"]["said_by_a_person"][0] == "Rye"


def test_connections_say_who_gets_the_data(web, sign_in, two_companies):
    admin = sign_in("company_admin", two_companies[0])
    found = admin.get("/api/company/connections").json()
    assert not found["ai_is_mock"] and found["search_is_connected"]
    assert found["ai_model"] == settings.gemini_model
    assert "the-secret" not in json.dumps(found)
