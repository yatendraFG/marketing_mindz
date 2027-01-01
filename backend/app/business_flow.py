"""Writes one business report: collect the numbers and findings, ask the AI, check
every number and source in the answer, save.

A LangGraph workflow like strategy_flow.py, and for the same reason a separate
program for each report:

    python -m app.business_flow <report id> <company id>
"""

import json
import re
import sys
from typing import Any, TypedDict

from pydantic import ValidationError
from sqlalchemy import Engine, select

from app import ai, business_numbers, planning, research_flow
from app.business_tasks import NEEDED, InsightText, ReportAnswer, business_report
from app.models import (
    BusinessReport,
    InsightKind,
    ResearchStatus,
    utc_now,
)
from app.profile import missing_info
from app.research_flow import MAX_TRIES, ResearchFailed
from app.schemas import MetricNumbers
from app.strategy_flow import company_knowledge
from app.tenancy import CompanySession

NOTHING_TO_SAY = (
    "There is nothing to report about yet. Add numbers of at least two complete"
    " periods, or do market research first."
)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
SMALL = 10  # "3 ideas" and "the next 2 weeks" are not facts about the company


class State(TypedDict, total=False):
    facts: dict[str, Any]
    sources: dict[str, dict[str, str]]
    numbers: list[dict[str, Any]]
    gaps: list[str]
    tries: int
    answer: ReportAnswer | None
    insights: list[InsightText]
    summary: str
    model: str
    is_sample: bool


def _values(text: str) -> set[float]:
    return {float(found.replace(",", "")) for found in _clean_numbers(text)}


def _clean_numbers(text: str) -> list[str]:
    # A date such as 1.2.2026 is not one number, so its parts are compared.
    found = []
    for number in _NUMBER.findall(text):
        plain = number.replace(",", "")
        found += [plain] if plain.count(".") < 2 else plain.split(".")
    return found


def known_numbers(facts: dict[str, Any]) -> set[float]:
    """Every number that the AI was given. Percentages may be rounded."""
    known = _values(json.dumps(facts, ensure_ascii=False))
    for metric in facts["business_numbers"]:
        for name in ("change_in_percent", "change_in_percent_since_last_year"):
            if metric[name] is not None:
                known.add(float(round(abs(float(metric[name])))))
    return known


def has_invented_number(text: str, known: set[float]) -> bool:
    return any(
        value not in known and not (value <= SMALL and value.is_integer())
        for value in _values(text)
    )


def usable(
    insights: list[InsightText], sources: dict[str, dict[str, str]], known: set[float]
) -> list[InsightText]:
    """Leaves out insights without a fitting source or with a number of its own."""
    unique = {}
    for insight in insights:
        evidence = [key for key in dict.fromkeys(insight.evidence) if key in sources]
        kinds = {sources[key]["kind"] for key in evidence}
        text = f"{insight.title}\n{insight.text}\n{insight.action or ''}"
        if (
            evidence
            and kinds & NEEDED.get(insight.kind, kinds)
            and not has_invented_number(text, known)
        ):
            key = (insight.kind, insight.title.casefold())
            unique.setdefault(key, insight.model_copy(update={"evidence": evidence}))
    order = list(InsightKind)
    return sorted(unique.values(), key=lambda insight: order.index(insight.kind))


def run(engine: Engine, report_id: int, company_id: int) -> None:
    """Saves the report, or raises ResearchFailed."""
    from langgraph.graph import END, START, StateGraph

    def open_session() -> CompanySession:
        """It can only reach this company's data."""
        db = CompanySession(engine)
        db.enter_company(company_id)
        return db

    # No step keeps the database busy while the AI is thinking.
    def collect(state: State) -> State:
        with open_session() as db:
            report = db.get(BusinessReport, report_id)
            if report is None:
                raise ResearchFailed("This report was removed.")
            missing = missing_info(db)
            if missing.required:  # removed after the report was asked for
                raise ResearchFailed(
                    "The business profile is not complete any more. Fill it in, and"
                    " start the report again."
                )
            metrics = business_numbers.numbers(
                db, report.period, planning.company_today(db)
            )
            facts, sources = company_knowledge(db)
            facts["period"] = report.period.value
            facts["business_numbers"] = business_numbers.for_ai(metrics, report.period)
            for metric in facts["business_numbers"]:
                sources[metric["id"]] = {"kind": "numbers", "label": metric["name"]}
            has_competitors = any(one["findings"] for one in facts["competitors"])
            if not (
                facts["business_numbers"] or facts["market_findings"] or has_competitors
            ):
                raise ResearchFailed(NOTHING_TO_SAY)
            facts["sources"] = [{"id": key} | value for key, value in sources.items()]
            gaps = list(missing.recommended)
            if not facts["business_numbers"]:
                gaps.append("business_numbers")
            if not facts["market_findings"]:
                gaps.append("market_research")
            if not has_competitors:
                gaps.append("competitor_research")
            return {
                "facts": facts,
                "sources": sources,
                "numbers": [
                    MetricNumbers(**metric).model_dump(mode="json")
                    for metric in metrics
                ],
                "gaps": gaps,
                "tries": 0,
                "insights": [],
            }

    def ask(state: State) -> State:
        tries = state["tries"] + 1
        try:
            result = ai.ask(business_report, state["facts"])
        except ValidationError:  # an answer in the wrong shape
            return {"tries": tries, "answer": None}
        return {
            "tries": tries,
            "answer": result.answer,
            "model": result.model,
            "is_sample": result.is_sample,
        }

    def check(state: State) -> State:
        answer, known = state["answer"], known_numbers(state["facts"])
        insights = usable(answer.insights, state["sources"], known) if answer else []
        summary = state.get("summary", "")
        if answer and not has_invented_number(answer.summary, known):
            summary = answer.summary
        if state["tries"] >= MAX_TRIES and not (insights and summary):
            raise ResearchFailed(
                "The AI gave no usable answer. Please start the report again."
            )
        return {"insights": insights, "summary": summary}

    def save(state: State) -> State:
        with open_session() as db:
            # Locked. It may have been given up in the meantime.
            report = db.scalar(
                select(BusinessReport)
                .where(BusinessReport.id == report_id)
                .with_for_update()
            )
            if report is None or report.status is not ResearchStatus.RUNNING:
                return {}
            report.status = ResearchStatus.READY
            report.summary = state["summary"]
            report.insights = [
                insight.model_dump(mode="json")
                | {"evidence": [state["sources"][key] for key in insight.evidence]}
                for insight in state["insights"]
            ]
            report.numbers = state["numbers"]
            report.gaps = state["gaps"]
            report.model = state["model"]
            report.is_sample = state["is_sample"]
            report.finished_at = utc_now()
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
        lambda state: "save" if state["insights"] and state["summary"] else "ask",
        ["ask", "save"],
    )
    graph.add_edge("save", END)
    graph.compile().invoke({})


def answer(engine: Engine, report_id: int, company_id: int) -> dict[str, str]:
    return research_flow.explain(lambda: run(engine, report_id, company_id))


if __name__ == "__main__":
    from app.database import engine

    print(json.dumps(answer(engine, int(sys.argv[1]), int(sys.argv[2]))))
