"""Writes one strategy: collect facts, ask the AI, check the evidence, save a draft.

A LangGraph workflow like research_flow.py, and for the same reason a separate
program for each strategy:

    python -m app.strategy_flow <strategy id> <company id>

The result is always a draft. Only people can send it for review or approve it.
"""

import json
import sys
from typing import Any, TypedDict

from pydantic import ValidationError
from sqlalchemy import Engine, func, select

from app import ai, business_numbers, planning, research_flow, suggested
from app.config import settings
from app.models import (
    BrandGuidelines,
    Competitor,
    Priority,
    ResearchFinding,
    ResearchKind,
    ResearchPeriod,
    ResearchRun,
    ResearchStatus,
    ReviewAction,
    Strategy,
    StrategyItem,
    StrategyReview,
    StrategySection,
    StrategyStatus,
    utc_now,
)
from app.profile import missing_info
from app.research_flow import MAX_TRIES, ResearchFailed
from app.strategy_tasks import Item, StrategyAnswer, marketing_strategy
from app.tenancy import CompanySession

PROFILE_FACTS = (
    "about",
    "industry",
    "category",
    "target_market",
    "location",
    "products",
    "audiences",
    "objectives",
    "marketing_goals",
)
NO_RESEARCH = "Do market research first. The strategy is based on it."


class State(TypedDict, total=False):
    facts: dict[str, Any]
    sources: dict[str, dict[str, str]]  # ID -> what is saved as evidence
    gaps: list[str]
    tries: int
    answer: StrategyAnswer | None  # empty when it cannot be used
    items: list[Item]
    model: str
    is_sample: bool


def latest_research(db: CompanySession, kind: ResearchKind) -> list[int]:
    """The newest finished run for each period, or for each competitor.

    Samples do not count once the real AI is connected.
    """
    query = (
        select(func.max(ResearchRun.id))
        .where(ResearchRun.kind == kind, ResearchRun.status == ResearchStatus.READY)
        .group_by(ResearchRun.period, ResearchRun.competitor_id)
    )
    if settings.ai_mode != "mock":
        query = query.where(ResearchRun.is_sample.is_(False))
    return sorted(db.scalars(query))


def _findings(db: CompanySession, kind: ResearchKind):
    """Without those that a user has switched off."""
    return db.execute(
        select(ResearchFinding, ResearchRun)
        .join(ResearchRun, ResearchRun.id == ResearchFinding.run_id)
        .where(
            ResearchFinding.run_id.in_(latest_research(db, kind)),
            ResearchFinding.is_used,
        )
        .order_by(ResearchFinding.run_id, ResearchFinding.position)
    ).all()


def company_knowledge(
    db: CompanySession,
) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """What is known about the company, and what each ID stands for."""
    facts = research_flow.company_facts(db)
    sources = {}

    def add(source_id: str, kind: str, label: str) -> str:
        sources[source_id] = {"kind": kind, "label": label}
        return source_id

    for name in PROFILE_FACTS:
        if facts[name]:
            add(f"profile-{name}", "profile", name)
    if brand := db.scalar(select(BrandGuidelines)):
        names = ("voice", "dos", "donts", "preferred_words", "banned_words")
        facts["brand"] = {name: getattr(brand, name) for name in names}
        if any(facts["brand"].values()):
            add("profile-brand", "profile", "brand")
    for number, section in enumerate(facts["documents"], 1):
        label = f"{section['source']}, {section['location']}"
        section["id"] = add(f"document-{number}", "document", label)

    facts["market_findings"] = [
        _finding(row, add(f"finding-{row.id}", "finding", row.title))
        | {"period": run.period and run.period.value}
        for row, run in _findings(db, ResearchKind.MARKET)
    ]
    competitors = select(Competitor).where(Competitor.is_confirmed)
    if settings.ai_mode != "mock":
        competitors = competitors.where(Competitor.is_sample.is_(False))
    found: dict[int, list] = {}
    for row, run in _findings(db, ResearchKind.COMPETITOR):
        found.setdefault(run.competitor_id, []).append(row)
    facts["competitors"] = [
        {
            "id": add(f"competitor-{one.id}", "competitor", one.name),
            "name": one.name,
            "notes": one.notes,
            "findings": [
                _finding(
                    row,
                    add(f"finding-{row.id}", "competitor", f"{one.name}: {row.title}"),
                )
                for row in found.get(one.id, [])
            ],
        }
        for one in db.scalars(competitors.order_by(Competitor.id))
    ]
    return facts, sources


def strategy_facts(
    db: CompanySession, strategy: Strategy
) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """All that the AI may know, and what each ID stands for."""
    facts, sources = company_knowledge(db)
    facts["months"] = strategy.months
    # Only here, and not for topics and posts: sales figures are not for customers.
    metrics = business_numbers.numbers(
        db, ResearchPeriod.MONTH, planning.company_today(db)
    )
    facts["business_numbers"] = business_numbers.for_ai(metrics, ResearchPeriod.MONTH)
    for metric in facts["business_numbers"]:
        sources[metric["id"]] = {"kind": "numbers", "label": metric["name"]}
    if strategy.based_on_id is not None:
        facts |= _previous(db, strategy.based_on_id)
    facts["sources"] = [{"id": key} | value for key, value in sources.items()]
    return facts, sources


def _finding(row: ResearchFinding, source_id: str) -> dict[str, Any]:
    return {
        "id": source_id,
        "category": row.category.value,
        "title": row.title,
        "summary": row.summary,
        "relevance": row.relevance,
        "published_on": row.published_on and row.published_on.isoformat(),
    }


def _previous(db: CompanySession, strategy_id: int) -> dict[str, Any]:
    """The strategy to improve, and what a person asked to change."""
    old = db.get(Strategy, strategy_id)
    if old is None:
        return {}
    items = db.scalars(
        select(StrategyItem)
        .where(StrategyItem.strategy_id == strategy_id)
        .order_by(StrategyItem.position)
    )
    return {
        "previous_strategy": {
            "title": old.title,
            "summary": old.summary,
            "items": [
                {
                    "section": item.section.value,
                    "title": item.title,
                    "text": item.text,
                    "reasoning": item.reasoning,
                    "top_rank": item.top_rank,
                    "period": item.period,
                    **suggested.values_of(item),
                }
                for item in items
            ],
        },
        "requested_changes": db.scalar(
            select(StrategyReview.comment)
            .where(
                StrategyReview.strategy_id == strategy_id,
                StrategyReview.action == ReviewAction.REVISION_REQUESTED,
            )
            .order_by(StrategyReview.id.desc())
            .limit(1)
        ),
    }


def usable(items: list[Item], sources: dict) -> list[Item]:
    """Leaves out evidence that does not exist, items that then have none, and
    repeated items. The rest comes in the order of the sections.
    """
    unique = {}
    for item in items:
        evidence = [key for key in dict.fromkeys(item.evidence) if key in sources]
        if evidence:
            key = (item.section, item.title.casefold())
            unique.setdefault(key, item.model_copy(update={"evidence": evidence}))
    order = list(StrategySection)
    return sorted(unique.values(), key=lambda item: order.index(item.section))


TOP = 5


def with_top(items: list[Item]) -> list[Item]:
    """Exactly the best five get a number, whatever numbers the AI gave.

    When it chose fewer, those with the highest priority follow.
    """
    priorities = [*Priority, None]
    best = sorted(
        range(len(items)),
        key=lambda place: (
            items[place].top_rank or len(items) + TOP,
            priorities.index(items[place].priority),
        ),
    )[:TOP]
    ranks = {place: rank for rank, place in enumerate(best, 1)}
    return [
        item.model_copy(update={"top_rank": ranks.get(place)})
        for place, item in enumerate(items)
    ]


def run(engine: Engine, strategy_id: int, company_id: int) -> None:
    """Saves the draft, or raises ResearchFailed."""
    from langgraph.graph import END, START, StateGraph

    def open_session() -> CompanySession:
        """It can only reach this company's data."""
        db = CompanySession(engine)
        db.enter_company(company_id)
        return db

    # No step keeps the database busy while the AI is thinking.
    def collect(state: State) -> State:
        with open_session() as db:
            strategy = db.get(Strategy, strategy_id)
            if strategy is None:
                raise ResearchFailed("This strategy was removed.")
            missing = missing_info(db)
            if missing.required:  # removed after the strategy was asked for
                raise ResearchFailed(
                    "The business profile is not complete any more. Fill it in, and"
                    " start the strategy again."
                )
            if not latest_research(db, ResearchKind.MARKET):
                raise ResearchFailed(NO_RESEARCH)
            facts, sources = strategy_facts(db, strategy)
            gaps = list(missing.recommended)
            if not any(one["findings"] for one in facts["competitors"]):
                gaps.append("competitor_research")
            return {"facts": facts, "sources": sources, "gaps": gaps, "tries": 0}

    def ask(state: State) -> State:
        tries = state["tries"] + 1
        try:
            result = ai.ask(marketing_strategy, state["facts"])
        except ValidationError:  # an answer in the wrong shape
            return {"tries": tries, "answer": None}
        return {
            "tries": tries,
            "answer": result.answer,
            "model": result.model,
            "is_sample": result.is_sample,
        }

    def check(state: State) -> State:
        answer = state["answer"]
        items = usable(answer.items, state["sources"]) if answer else []
        if {item.section for item in items} == set(StrategySection):
            return {"items": with_top(items)}
        if state["tries"] >= MAX_TRIES:
            raise ResearchFailed(
                "The AI gave no usable answer. Please start the strategy again."
            )
        return {"items": []}

    def save(state: State) -> State:
        with open_session() as db:
            # Locked. It may have been removed, or given up, in the meantime.
            strategy = db.scalar(
                select(Strategy).where(Strategy.id == strategy_id).with_for_update()
            )
            if strategy is None or strategy.status is not StrategyStatus.WRITING:
                return {}
            db.add_all(
                StrategyItem(
                    strategy_id=strategy_id,
                    position=position,
                    section=item.section,
                    title=item.title,
                    text=item.text,
                    reasoning=item.reasoning,
                    evidence=[state["sources"][key] for key in item.evidence],
                    top_rank=item.top_rank,
                    period=item.period,
                    **suggested.values_of(item),
                )
                for position, item in enumerate(state["items"], 1)
            )
            strategy.status = StrategyStatus.DRAFT
            strategy.title = state["answer"].title
            strategy.summary = state["answer"].summary
            strategy.gaps = state["gaps"]
            strategy.model = state["model"]
            strategy.is_sample = state["is_sample"]
            strategy.changed_at = utc_now()
            # A person asked for this new version, so the old one is closed now.
            # It stays open when the AI fails.
            if strategy.based_on_id is not None:
                old = db.scalar(
                    select(Strategy)
                    .where(Strategy.id == strategy.based_on_id)
                    .with_for_update()
                )
                if old and old.status is StrategyStatus.REVISION_REQUESTED:
                    old.status = StrategyStatus.REPLACED
            db.commit()
        return {}

    graph = StateGraph(State)
    for step in (collect, ask, check, save):
        graph.add_node(step.__name__, step)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "ask")
    graph.add_edge("ask", "check")
    graph.add_conditional_edges(
        "check", lambda state: "save" if state["items"] else "ask", ["ask", "save"]
    )
    graph.add_edge("save", END)
    graph.compile().invoke({})


def answer(engine: Engine, strategy_id: int, company_id: int) -> dict[str, str]:
    return research_flow.explain(lambda: run(engine, strategy_id, company_id))


if __name__ == "__main__":
    from app.database import engine

    print(json.dumps(answer(engine, int(sys.argv[1]), int(sys.argv[2]))))
