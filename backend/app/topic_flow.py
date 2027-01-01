"""Writes the topics of one month, or one topic again: collect facts, ask the AI,
check the answer, save. Like strategy_flow.py, a separate program each time:

    python -m app.topic_flow plan <plan id> <company id>
    python -m app.topic_flow topic <topic id> <company id>

The topics always go into review. Only people can approve them.
"""

import json
import sys
from collections.abc import Callable
from datetime import date
from typing import Any, NamedTuple, TypedDict

from pydantic import ValidationError
from sqlalchemy import Engine, select

from app import ai, claims, planning, research_flow, suggested
from app.config import settings
from app.models import (
    ResearchStatus,
    ReviewAction,
    Strategy,
    StrategyItem,
    Topic,
    TopicPlan,
    TopicReview,
    TopicStatus,
    utc_now,
)
from app.planning import Week
from app.profile import missing_info
from app.research_flow import MAX_TRIES, ResearchFailed
from app.strategy_flow import company_knowledge
from app.tenancy import CompanySession
from app.topic_tasks import PlannedTopic, TopicText, monthly_topics, topic_again

SAMPLE_STRATEGY = (
    "The strategy behind this is only a sample. Approve a real strategy first."
)


class Facts(NamedTuple):
    facts: dict[str, Any]  # all that the AI may know
    sources: dict[str, dict[str, str]]  # ID -> what is saved as evidence
    gaps: list[str]


class State(TypedDict, total=False):
    known: Facts
    tries: int
    result: ai.Result | None  # empty when the answer has the wrong shape
    topics: list[TopicText]
    problems: list[str]  # what the last answer said without a fact for it
    note: str | None  # what the user should know about the answer


def collect_strategy(db: CompanySession, strategy_id: int | None) -> Facts:
    """What is known about the company, with the strategy as a source too."""
    if strategy_id is None:  # see quick_posts.py
        raise ResearchFailed(
            "This post was made without a strategy, so the AI has nothing to base it"
            " on. Write the text yourself."
        )
    strategy = db.get(Strategy, strategy_id)
    if strategy.is_sample and settings.ai_mode != "mock":
        raise ResearchFailed(SAMPLE_STRATEGY)
    missing = missing_info(db)
    if missing.required:  # removed after the topics were asked for
        raise ResearchFailed(
            "The business profile is not complete any more. Fill it in, and try again."
        )
    facts, sources = company_knowledge(db)
    items = db.scalars(
        select(StrategyItem)
        .where(StrategyItem.strategy_id == strategy_id)
        .order_by(StrategyItem.position)
    )
    facts["strategy"] = {
        "title": strategy.title,
        "summary": strategy.summary,
        "items": [
            {
                "id": f"strategy-{item.id}",
                "section": item.section.value,
                "title": item.title,
                "text": item.text,
                "top_rank": item.top_rank,
                "period": item.period,
                **suggested.values_of(item),
            }
            for item in items
        ],
    }
    sources |= {
        item["id"]: {"kind": "strategy", "label": item["title"]}
        for item in facts["strategy"]["items"]
    }
    facts["sources"] = [{"id": key} | value for key, value in sources.items()]
    return Facts(facts, sources, missing.recommended)


def with_evidence(topic: TopicText, sources: dict) -> TopicText | None:
    """The topic without evidence that does not exist. Nothing when none is left."""
    evidence = [key for key in dict.fromkeys(topic.evidence) if key in sources]
    return topic.model_copy(update={"evidence": evidence}) if evidence else None


def usable(
    topics: list[PlannedTopic], sources: dict, weeks: list[Week], known: list[str]
) -> list[PlannedTopic]:
    """Leaves out topics without evidence, on other days, or that are repeated,
    and more topics in a week than were asked for.
    """
    titles = {title.casefold() for title in known}
    room = [week.topics for week in weeks]
    week_of = {day: number for number, week in enumerate(weeks) for day in week.days}
    kept = []
    for topic in topics:
        week = week_of.get(topic.planned_on)
        topic = with_evidence(topic, sources)
        if topic is None or week is None or not room[week]:
            continue
        if topic.title.casefold() not in titles:
            titles.add(topic.title.casefold())
            room[week] -= 1
            kept.append(topic)
    return sorted(kept, key=lambda topic: topic.planned_on)


def _run(
    engine: Engine,
    company_id: int,
    task: ai.Task,
    collect: Callable[[CompanySession], Facts],
    check: Callable[[Any, Facts], tuple[list[TopicText], int]],
    save: Callable[[CompanySession, State], None],
) -> None:
    """check returns the usable topics, and how many there should be."""
    from langgraph.graph import END, START, StateGraph

    def open_session() -> CompanySession:
        """It can only reach this company's data."""
        db = CompanySession(engine)
        db.enter_company(company_id)
        return db

    # No step keeps the database busy while the AI is thinking.
    def collect_step(state: State) -> State:
        with open_session() as db:
            return {"known": collect(db), "tries": 0}

    def ask_step(state: State) -> State:
        try:
            facts = state["known"].facts
            if state.get("problems"):
                facts = facts | {"problems": state["problems"]}
            result = ai.ask(task, facts)
        except ValidationError:  # an answer in the wrong shape
            result = None
        return {"tries": state["tries"] + 1, "result": result}

    def check_step(state: State) -> State:
        result = state["result"]
        topics, wanted = check(result.answer, state["known"]) if result else ([], 1)
        # A topic that claims something untrue would end up in every post about it.
        checked = claims.check(
            state["known"].facts,
            {str(key): f"{one.title}\n{one.text}" for key, one in enumerate(topics)},
        )
        topics = [one for key, one in enumerate(topics) if str(key) not in checked.found]
        unchecked = None if checked.is_done else claims.NOT_CHECKED
        if len(topics) >= wanted:
            return {"topics": topics, "note": unchecked}
        if state["tries"] < MAX_TRIES:
            problems = [
                f"The facts about the company do not say: {statement}"
                for statements in checked.found.values()
                for statement in statements
            ]
            return {"topics": [], "problems": problems}
        if not topics and checked.found:
            raise ResearchFailed(
                "The AI wrote things about your company that your information does not"
                " say. Add them to the business profile or a document when they are"
                " true, or try again."
            )
        if not topics:
            raise ResearchFailed("The AI gave no usable answer. Please try again.")
        note = f"Only {len(topics)} of {wanted} topics from the AI could be used."
        if checked.found:
            note += " Others said things that your information does not say."
        return {"topics": topics, "note": " ".join(filter(None, (note, unchecked)))}

    def save_step(state: State) -> State:
        with open_session() as db:
            save(db, state)
            db.commit()
        return {}

    graph = StateGraph(State)
    graph.add_node("collect", collect_step)
    graph.add_node("ask", ask_step)
    graph.add_node("check", check_step)
    graph.add_node("save", save_step)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "ask")
    graph.add_edge("ask", "check")
    graph.add_conditional_edges(
        "check", lambda state: "save" if state["topics"] else "ask", ["ask", "save"]
    )
    graph.add_edge("save", END)
    graph.compile().invoke({})


def _known_topics(db: CompanySession, month: date) -> list[str]:
    """Also the rejected ones, so that the AI does not suggest them again."""
    return db.scalars(
        select(Topic.title)
        .where(Topic.planned_on >= month, Topic.planned_on < planning.next_month(month))
        .order_by(Topic.planned_on, Topic.id)
    ).all()


def write_plan(engine: Engine, plan_id: int, company_id: int) -> None:
    """Saves the topics of a month, or raises ResearchFailed."""
    weeks: list[Week] = []

    def collect(db: CompanySession) -> Facts:
        plan = db.get(TopicPlan, plan_id)
        if plan is None:
            raise ResearchFailed("This plan was removed.")
        today = planning.company_today(db)
        if not planning.weeks_of(plan.month, today, plan.per_week):
            raise ResearchFailed("This month has no days left. Choose the next month.")
        weeks[:] = planning.open_weeks(db, plan.month, today, plan.per_week)
        if not weeks:
            raise ResearchFailed(planning.MONTH_IS_FULL)
        known = collect_strategy(db, plan.strategy_id)
        known.facts["weeks"] = [
            {"days": [day.isoformat() for day in week.days], "topics": week.topics}
            for week in weeks
        ]
        known.facts["known_topics"] = _known_topics(db, plan.month)
        return known

    def check(answer, known: Facts):
        titles = known.facts["known_topics"]
        topics = usable(answer.topics, known.sources, weeks, titles)
        return topics, sum(week.topics for week in weeks)

    def save(db: CompanySession, state: State) -> None:
        # Locked. It may have been removed, or given up, in the meantime.
        plan = db.scalar(
            select(TopicPlan).where(TopicPlan.id == plan_id).with_for_update()
        )
        if plan is None or plan.status is not ResearchStatus.RUNNING:
            return
        result, known = state["result"], state["known"]
        db.add_all(
            Topic(
                plan_id=plan_id,
                strategy_id=plan.strategy_id,
                planned_on=topic.planned_on,
                is_sample=result.is_sample,
                status=TopicStatus.IN_REVIEW,
                **_text(topic, known),
            )
            for topic in state["topics"]
        )
        plan.status = ResearchStatus.READY
        plan.error = state["note"]
        plan.gaps = known.gaps
        plan.model = result.model
        plan.is_sample = result.is_sample
        plan.finished_at = utc_now()

    _run(engine, company_id, monthly_topics, collect, check, save)


def write_again(engine: Engine, topic_id: int, company_id: int) -> None:
    """Saves the new text of one topic, or raises ResearchFailed."""

    def collect(db: CompanySession) -> Facts:
        topic = db.get(Topic, topic_id)
        if topic is None:
            raise ResearchFailed("This topic was removed.")
        known = collect_strategy(db, topic.strategy_id)
        known.facts["topic"] = {
            "planned_on": topic.planned_on.isoformat(),
            "kind": topic.kind.value,
            "title": topic.title,
            "text": topic.text,
            "reasoning": topic.reasoning,
            "planned_time": topic.planned_time,
            **suggested.values_of(topic),
        }
        known.facts["requested_changes"] = db.scalar(
            select(TopicReview.comment)
            .where(
                TopicReview.topic_id == topic_id,
                TopicReview.action == ReviewAction.REVISION_REQUESTED,
            )
            .order_by(TopicReview.id.desc())
            .limit(1)
        )
        known.facts["said_by_a_person"] = [known.facts["requested_changes"]]
        if topic.added_by_id is not None:
            known.facts["said_by_a_person"] += [topic.title, topic.text]
        return known

    def check(answer: TopicText, known: Facts):
        topic = with_evidence(answer, known.sources)
        return ([topic] if topic else []), 1

    def save(db: CompanySession, state: State) -> None:
        topic = db.scalar(select(Topic).where(Topic.id == topic_id).with_for_update())
        if topic is None or topic.status is not TopicStatus.WRITING:
            return
        # The page that gave the idea stays known.
        idea = [item for item in topic.evidence if "url" in item]
        for name, value in _text(state["topics"][0], state["known"]).items():
            setattr(topic, name, value)
        topic.evidence = idea + topic.evidence
        topic.is_sample = state["result"].is_sample
        topic.status = TopicStatus.IN_REVIEW
        topic.changed_at = utc_now()

    _run(engine, company_id, topic_again, collect, check, save)


def _text(topic: TopicText, known: Facts) -> dict[str, Any]:
    return {
        "kind": topic.kind,
        "title": topic.title,
        "text": topic.text,
        "reasoning": topic.reasoning,
        "planned_time": topic.planned_time,
        **suggested.values_of(topic),
        "evidence": [known.sources[key] for key in topic.evidence],
    }


WORK = {"plan": write_plan, "topic": write_again}


def answer(engine: Engine, what: str, row_id: int, company_id: int) -> dict[str, str]:
    return research_flow.explain(lambda: WORK[what](engine, row_id, company_id))


if __name__ == "__main__":
    from app.database import engine

    print(json.dumps(answer(engine, sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))))
