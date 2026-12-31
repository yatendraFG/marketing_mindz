"""Does one piece of research: collect facts, ask the AI, check the answer, save.

The steps are a LangGraph workflow. LangGraph and the search model need a lot of
memory, so the worker runs this file as a separate program for each research:

    python -m app.research_flow <run id> <company id>

It prints {} when the findings are saved, or {"error": "..."} for the user.
Nothing here can approve or publish anything.
"""

import json
import sys
from typing import Any, TypedDict

from pydantic import ValidationError
from sqlalchemy import Engine, select

from app import ai, embeddings, knowledge
from app.models import (
    Audience,
    BusinessProfile,
    Company,
    Objective,
    Product,
    ResearchFinding,
    ResearchRun,
    ResearchStatus,
    utc_now,
)
from app.profile import missing_info
from app.research_tasks import Finding, market_research
from app.tenancy import CompanySession

MAX_TRIES = 2  # each try costs money once the real AI is connected
SECTIONS_PER_QUESTION = 5
# What to look up in the company's own documents and website.
QUESTIONS = (
    "What does the company sell, and what makes it different?",
    "Who are the customers, and what do they need?",
    "What are the company's plans, market and challenges?",
)


class ResearchFailed(Exception):
    """The message is shown to the user."""


class State(TypedDict, total=False):
    facts: dict[str, Any]
    gaps: list[str]
    tries: int
    findings: list[Finding]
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
        "documents": list(sections.values()),
    }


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
            return {
                "facts": company_facts(db),
                "gaps": missing.recommended,
                "tries": 0,
            }

    def ask(state: State) -> State:
        tries = state["tries"] + 1
        try:
            result = ai.ask(market_research, state["facts"])
        except ValidationError:  # an answer in the wrong shape
            return {"tries": tries, "findings": []}
        return {
            "tries": tries,
            "findings": result.answer.findings,
            "model": result.model,
            "is_sample": result.is_sample,
        }

    def check(state: State) -> State:
        findings = state["findings"]
        if findings:
            findings = usable(findings, state["is_sample"])
        if not findings and state["tries"] >= MAX_TRIES:
            raise ResearchFailed(
                "The AI gave no usable answer. Please start the research again."
            )
        return {"findings": findings}

    def save(state: State) -> State:
        with open_session() as db:
            # Locked. It may have been removed, or given up, in the meantime.
            row = db.scalar(
                select(ResearchRun).where(ResearchRun.id == run_id).with_for_update()
            )
            if row is None or row.status is not ResearchStatus.RUNNING:
                return {}
            row.status = ResearchStatus.READY
            row.gaps = state["gaps"]
            row.model = state["model"]
            row.is_sample = state["is_sample"]
            row.finished_at = utc_now()
            db.add_all(
                ResearchFinding(run_id=run_id, position=position, **finding.model_dump())
                for position, finding in enumerate(state["findings"], 1)
            )
            db.commit()
        return {}

    graph = StateGraph(State)
    for step in (collect, ask, check, save):
        graph.add_node(step.__name__, step)
    graph.add_edge(START, "collect")
    graph.add_edge("collect", "ask")
    graph.add_edge("ask", "check")
    graph.add_conditional_edges(
        "check", lambda state: "save" if state["findings"] else "ask", ["save", "ask"]
    )
    graph.add_edge("save", END)
    graph.compile().invoke({})


def answer(engine: Engine, run_id: int, company_id: int) -> dict[str, str]:
    try:
        run(engine, run_id, company_id)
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
