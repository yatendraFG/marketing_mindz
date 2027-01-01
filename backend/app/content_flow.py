"""Writes the content of one topic for one platform: collect facts, ask the AI,
check the answer, save. Like strategy_flow.py, a separate program each time:

    python -m app.content_flow <content id> <company id>

The result is always a draft. Nothing here can approve or publish it.
"""

import json
import sys
from typing import Any, TypedDict

from pydantic import ValidationError
from sqlalchemy import Engine, select

from app import ai, claims, research_flow, suggested
from app.config import settings
from app.content_tasks import TASKS
from app.models import (
    Content,
    ContentRewrite,
    ContentStatus,
    ContentText,
    Topic,
    TopicStatus,
    utc_now,
)
from app.platforms import RULES, banned_words_in, posted_text, text_problems
from app.research_flow import MAX_TRIES, ResearchFailed
from app.tenancy import CompanySession
from app.topic_flow import collect_strategy

TEXT_FIELDS = tuple(ContentText.__annotations__)


class State(TypedDict, total=False):
    facts: dict[str, Any]
    topic_version: int
    tries: int
    result: ai.Result | None  # the last answer that can be used
    problems: list[str]  # what is wrong with it
    note: str | None  # what a person should check


def _collect(db: CompanySession, content: Content) -> State:
    topic = db.get(Topic, content.topic_id)
    if topic.status is not TopicStatus.APPROVED:  # changed after it was asked for
        raise ResearchFailed(
            "The topic is not approved any more. Approve it, and try again."
        )
    if topic.is_sample and settings.ai_mode != "mock":
        raise ResearchFailed(
            "The topic behind this is only a sample. Approve a real topic first."
        )
    facts = collect_strategy(db, topic.strategy_id).facts
    facts["topic"] = {
        "planned_on": topic.planned_on.isoformat(),
        "kind": topic.kind.value,
        "title": topic.title,
        "text": topic.text,
        "reasoning": topic.reasoning,
        **suggested.values_of(topic),
        "evidence": topic.evidence,
        "written_by_a_person": topic.added_by_id is not None,
    }
    said = [topic.title, topic.text] if topic.added_by_id is not None else []
    facts["platform"] = content.platform.value
    comment = db.scalar(
        select(ContentRewrite.comment)
        .where(ContentRewrite.content_id == content.id)
        .order_by(ContentRewrite.id.desc())
        .limit(1)
    )
    if comment is not None:
        facts["requested_changes"] = comment
        facts["previous_content"] = {
            name: getattr(content, name) for name in RULES[content.platform].fields
        }
        said.append(comment)
    facts["said_by_a_person"] = said
    return {"facts": facts, "topic_version": topic.version, "tries": 0}


def write(engine: Engine, content_id: int, company_id: int) -> None:
    """Saves the text as a draft, or raises ResearchFailed."""
    from langgraph.graph import END, START, StateGraph

    def open_session() -> CompanySession:
        """It can only reach this company's data."""
        db = CompanySession(engine)
        db.enter_company(company_id)
        return db

    with open_session() as db:
        content = db.get(Content, content_id)
        if content is None:
            raise ResearchFailed("This content was removed.")
        platform = content.platform

    # No step keeps the database busy while the AI is thinking.
    def collect(state: State) -> State:
        with open_session() as db:
            content = db.get(Content, content_id)
            if content is None:
                raise ResearchFailed("This content was removed.")
            return _collect(db, content)

    def ask(state: State) -> State:
        facts = state["facts"]
        if state.get("problems"):
            facts = facts | {"problems": state["problems"]}
        tries = state["tries"] + 1
        try:
            return {"tries": tries, "result": ai.ask(TASKS[platform], facts)}
        except ValidationError:  # the wrong shape: an earlier answer stays
            return {"tries": tries}

    def check(state: State) -> State:
        result = state.get("result")
        if result is None:
            if state["tries"] >= MAX_TRIES:
                raise ResearchFailed("The AI gave no usable answer. Please try again.")
            return {"problems": []}
        text = Content(**result.answer.model_dump())
        banned = (state["facts"].get("brand") or {}).get("banned_words") or []
        problems = text_problems(platform, text)
        problems += banned_words_in(platform, text, banned)
        # The prompts are not published.
        words = (text.title, posted_text(platform, text))
        checked = claims.check(
            state["facts"], {"post": "\n\n".join(filter(None, words))}
        )
        found = checked.found.get("post", [])
        problems += [f"The facts about the company do not say: {one}" for one in found]
        note = None if checked.is_done else claims.NOT_CHECKED
        return {"problems": problems, "note": claims.note(found) if found else note}

    def what_next(state: State) -> str:
        # A draft with problems is still useful: the page shows what is wrong.
        done = state.get("result") and not state["problems"]
        return "save" if done or state["tries"] >= MAX_TRIES else "ask"

    def save(state: State) -> State:
        result = state["result"]
        text = result.answer.model_dump()
        with open_session() as db:
            # Locked. It may have been removed, or given up, in the meantime.
            content = db.scalar(
                select(Content).where(Content.id == content_id).with_for_update()
            )
            if content is None or content.status is not ContentStatus.WRITING:
                return {}
            for name in TEXT_FIELDS:
                setattr(content, name, text.get(name, [] if name == "hashtags" else None))
            content.topic_version = state["topic_version"]
            content.model = result.model
            content.is_sample = result.is_sample
            content.status = ContentStatus.DRAFT
            content.error = state.get("note")
            content.changed_at = utc_now()
            db.commit()
        return {}

    graph = StateGraph(State)
    for name, step in (("collect", collect), ("ask", ask), ("check", check)):
        graph.add_node(name, step)
    graph.add_node("save", save)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "ask")
    graph.add_edge("ask", "check")
    graph.add_conditional_edges("check", what_next, ["ask", "save"])
    graph.add_edge("save", END)
    graph.compile().invoke({})


def answer(engine: Engine, content_id: int, company_id: int) -> dict[str, str]:
    return research_flow.explain(lambda: write(engine, content_id, company_id))


if __name__ == "__main__":
    from app.database import engine

    print(json.dumps(answer(engine, int(sys.argv[1]), int(sys.argv[2]))))
