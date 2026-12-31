"""Does one piece of research: collect facts, ask the AI, check the answer, save.

The steps are a LangGraph workflow. LangGraph and the search model need a lot of
memory, so the worker runs this file as a separate program for each research:

    python -m app.research_flow <run id> <company id>

It prints {} when the findings are saved, or {"error": "..."} for the user.
Nothing here can approve or publish anything.
"""

import json
import sys
from collections.abc import Callable
from typing import Any, TypedDict

from pydantic import ValidationError
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError

from app import ai, embeddings, knowledge
from app.competitors import MAX_COMPETITORS
from app.config import settings
from app.models import (
    Audience,
    BusinessProfile,
    Company,
    Competitor,
    CompetitorSection,
    MarketingGoal,
    Objective,
    Product,
    ResearchFinding,
    ResearchKind,
    ResearchRun,
    ResearchStatus,
    utc_now,
)
from app.profile import missing_info
from app.research_tasks import (
    Finding,
    SuggestedCompetitor,
    competitor_research,
    market_research,
    suggest_competitors,
)
from app.tenancy import CompanySession

MAX_TRIES = 2  # each try costs money once the real AI is connected
SECTIONS_PER_QUESTION = 5
SECTIONS_PER_COMPETITOR = 60  # of their website; at most 60,000 characters
# What to look up in the company's own documents and website.
QUESTIONS = (
    "What does the company sell, and what makes it different?",
    "Who are the customers, and what do they need?",
    "What are the company's plans, market and challenges?",
)


TASKS = {
    ResearchKind.MARKET: market_research,
    ResearchKind.COMPETITOR: competitor_research,
    ResearchKind.SUGGESTIONS: suggest_competitors,
}


class ResearchFailed(Exception):
    """The message is shown to the user."""


class State(TypedDict, total=False):
    kind: ResearchKind
    facts: dict[str, Any]
    gaps: list[str]
    tries: int
    # Empty when the answer cannot be used.
    found: list[Finding] | list[SuggestedCompetitor] | None
    model: str
    is_sample: bool


def company_facts(db: CompanySession) -> dict[str, Any]:
    """All that the AI may know: only data of this session's company."""
    profile = db.scalar(select(BusinessProfile))
    sections = {}
    for question in QUESTIONS:
        for section in knowledge.search(db, question, SECTIONS_PER_QUESTION):
            sections[section.id] = {
                "source": section.document_name,
                "location": section.location,
                "text": section.text,
            }
    return {
        "company": db.scalar(select(Company.name).where(Company.id == db.company_id)),
        "about": profile.about,
        "industry": profile.industry,
        "category": profile.category,
        "target_market": profile.target_market,
        "location": profile.location,
        "website": profile.website,
        "products": [
            {"kind": row.kind.value, "name": row.name, "description": row.description}
            for row in db.scalars(select(Product).order_by(Product.id))
        ],
        "audiences": [
            {"name": row.name, "needs": row.needs}
            for row in db.scalars(select(Audience).order_by(Audience.id))
        ],
        "objectives": db.scalars(
            select(Objective.description).order_by(Objective.id)
        ).all(),
        "marketing_goals": db.scalars(
            select(MarketingGoal.description).order_by(MarketingGoal.id)
        ).all(),
        "documents": list(sections.values()),
    }


def competitor_facts(db: CompanySession, competitor_id: int) -> dict[str, Any]:
    competitor = db.get(Competitor, competitor_id)
    if competitor.is_sample and settings.ai_mode != "mock":
        raise ResearchFailed(
            "This competitor is only a sample. Remove it, and add a real one."
        )
    sections = db.scalars(
        select(CompetitorSection)
        .where(CompetitorSection.competitor_id == competitor_id)
        .order_by(CompetitorSection.position)
        .limit(SECTIONS_PER_COMPETITOR)
    )
    return {
        "competitor": competitor.name,
        "competitor_website": competitor.website,
        "competitor_notes": competitor.notes,
        "competitor_pages": [
            {"location": section.location, "text": section.text}
            for section in sections
        ],
    }


def add_suggestions(
    db: CompanySession, suggestions: list[SuggestedCompetitor], is_sample: bool
) -> None:
    """Adds what still fits in the list. A person has to confirm each one."""
    # Locked in the same way as when somebody adds a competitor.
    db.execute(select(Company.id).where(Company.id == db.company_id).with_for_update())
    room = MAX_COMPETITORS - db.scalar(select(func.count(Competitor.id)))
    for suggestion in suggestions:
        if room <= 0:
            break
        try:
            with db.begin_nested():
                db.add(
                    Competitor(
                        name=suggestion.name,
                        website=suggestion.website,
                        notes=suggestion.reason,
                        is_confirmed=False,
                        is_sample=is_sample,
                    )
                )
            room -= 1
        except IntegrityError:
            pass  # MySQL decides whether this name is already in the list


def usable(findings: list[Finding], is_sample: bool) -> list[Finding]:
    """Leaves out repeated findings, and real ones that name no source."""
    unique = {}
    for finding in findings:
        if is_sample or finding.source_url or finding.source_name:
            key = (finding.category, finding.title.casefold())
            unique.setdefault(key, finding)
    return list(unique.values())


def run(engine: Engine, run_id: int, company_id: int) -> None:
    """Saves the findings, or raises ResearchFailed."""
    from langgraph.graph import END, START, StateGraph

    def open_session() -> CompanySession:
        """It can only reach this company's data."""
        db = CompanySession(engine)
        db.enter_company(company_id)
        return db

    # No step keeps the database busy while the AI is thinking.
    def collect(state: State) -> State:
        with open_session() as db:
            missing = missing_info(db)
            if missing.required:  # removed after the research was asked for
                raise ResearchFailed(
                    "The business profile is not complete any more. Fill it in, and"
                    " start the research again."
                )
            row = db.get(ResearchRun, run_id)
            if row is None:
                raise ResearchFailed("This research was removed.")
            facts, gaps = company_facts(db), missing.recommended
            if row.kind is ResearchKind.MARKET:
                facts["period"] = row.period.value
            if row.kind is ResearchKind.COMPETITOR:
                facts |= competitor_facts(db, row.competitor_id)
                if not facts["competitor_pages"]:
                    gaps = [*gaps, "competitor_website"]
            if row.kind is ResearchKind.SUGGESTIONS:
                facts["known_competitors"] = db.scalars(
                    select(Competitor.name).order_by(Competitor.id)
                ).all()
            return {"kind": row.kind, "facts": facts, "gaps": gaps, "tries": 0}

    def ask(state: State) -> State:
        tries = state["tries"] + 1
        try:
            result = ai.ask(TASKS[state["kind"]], state["facts"])
        except ValidationError:  # an answer in the wrong shape
            return {"tries": tries, "found": None}
        answer = result.answer
        return {
            "tries": tries,
            "found": answer.competitors
            if state["kind"] is ResearchKind.SUGGESTIONS
            else answer.findings,
            "model": result.model,
            "is_sample": result.is_sample,
        }

    def check(state: State) -> State:
        found = state["found"]
        # No suggestions at all is an answer too, but research must find something.
        if found is not None and state["kind"] is not ResearchKind.SUGGESTIONS:
            found = usable(found, state["is_sample"]) or None
        if found is None and state["tries"] >= MAX_TRIES:
            raise ResearchFailed(
                "The AI gave no usable answer. Please start the research again."
            )
        return {"found": found}

    def save(state: State) -> State:
        with open_session() as db:
            # Locked. It may have been removed, or given up, in the meantime.
            row = db.scalar(
                select(ResearchRun).where(ResearchRun.id == run_id).with_for_update()
            )
            if row is None or row.status is not ResearchStatus.RUNNING:
                return {}
            if state["kind"] is ResearchKind.SUGGESTIONS:
                add_suggestions(db, state["found"], state["is_sample"])
            else:
                db.add_all(
                    ResearchFinding(
                        run_id=run_id, position=position, **finding.model_dump()
                    )
                    for position, finding in enumerate(state["found"], 1)
                )
            row.status = ResearchStatus.READY
            row.gaps = state["gaps"]
            row.model = state["model"]
            row.is_sample = state["is_sample"]
            row.finished_at = utc_now()
            db.commit()
        return {}

    graph = StateGraph(State)
    for step in (collect, ask, check, save):
        graph.add_node(step.__name__, step)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "ask")
    graph.add_edge("ask", "check")
    graph.add_conditional_edges(
        "check",
        lambda state: "ask" if state["found"] is None else "save",
        ["ask", "save"],
    )
    graph.add_edge("save", END)
    graph.compile().invoke({})


def answer(engine: Engine, run_id: int, company_id: int) -> dict[str, str]:
    return explain(lambda: run(engine, run_id, company_id))


def explain(work: Callable[[], None]) -> dict[str, str]:
    """Does the work. Problems become {"error": "..."}, in words for the user."""
    try:
        work()
    except (ResearchFailed, ai.AiUnavailable) as error:
        return {"error": str(error)}
    except embeddings.ModelUnavailable:
        return {
            "error": "The company's documents could not be searched. The search needs"
            " the internet once, to download its model."
        }
    return {}


if __name__ == "__main__":
    from app.database import engine

    print(json.dumps(answer(engine, int(sys.argv[1]), int(sys.argv[2]))))
