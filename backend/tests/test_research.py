"""Market research: the API, the workflow, and the worker that runs it."""

import os
import subprocess
import sys

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

import worker
from app import ai, embeddings, knowledge, research_flow, research_tasks, web_search
from app.config import settings
from app.models import (
    Audience,
    AuditLog,
    Base,
    BusinessProfile,
    Company,
    Document,
    DocumentKind,
    DocumentSection,
    DocumentStatus,
    MarketingGoal,
    Objective,
    Product,
    ProductKind,
    ResearchFinding,
    ResearchKind,
    ResearchPeriod,
    ResearchRun,
    ResearchStatus,
    Role,
    User,
)

URL = "/api/research"
MARKET = f"{URL}/market"
MONTH = {"period": "month"}


# What strategies and topics say about for whom, why, where and how.
SUGGESTED = {
    "audience": "Families",
    "objective": "More orders",
    "platform": "facebook",
    "post_type": "video",
    "priority": "high",
}


def fill_profile(db, company, word="Gamma"):
    owned = {"company_id": company.id}
    db.add_all(
        [
            BusinessProfile(
                about=f"{word} about",
                industry=f"{word} industry",
                target_market=f"{word} market",
                category=f"{word} category",
                **owned,
            ),
            Product(kind=ProductKind.PRODUCT, name=f"{word} bread", **owned),
            Audience(name=f"{word} parents", needs=f"{word} needs", **owned),
            Objective(description=f"{word} objective", **owned),
            MarketingGoal(description=f"{word} goal", **owned),
        ]
    )
    db.commit()


# The API


@pytest.fixture
def editor(sign_in, two_companies, db):
    fill_profile(db, two_companies[0])
    return sign_in(Role.MARKETING_MANAGER, two_companies[0])


def finish(db, run_id, titles=("One", "Two")):
    """What the workflow would save."""
    run = db.get(ResearchRun, run_id)
    run.status = ResearchStatus.READY
    db.add_all(
        ResearchFinding(
            company_id=run.company_id,
            run_id=run_id,
            position=position,
            category="trend",
            title=title,
            summary="S",
            relevance="R",
        )
        for position, title in enumerate(titles, 1)
    )
    db.commit()


def test_asking_for_research(editor, db):
    assert editor.get(MARKET).json() == []
    response = editor.post(MARKET, json=MONTH)
    assert response.status_code == 202
    run = response.json()
    assert (run["status"], run["error"], run["is_sample"]) == ("waiting", None, None)
    assert run["requested_by"]
    # A second click does not start it twice, also while it is running.
    assert editor.post(MARKET, json=MONTH).json() == run
    db.execute(update(ResearchRun).values(status=ResearchStatus.RUNNING))
    db.commit()
    assert editor.post(MARKET, json=MONTH).json()["id"] == run["id"]
    actions = db.scalars(select(AuditLog.action)).all()
    assert actions.count("market_research_requested") == 1


def test_the_period_of_market_research(editor, db):
    for wrong in ({}, {"period": "year"}, {"period": None}):
        assert editor.post(MARKET, json=wrong).status_code == 422
    run = editor.post(MARKET, json={"period": "quarter"}).json()
    assert run["period"] == "quarter"
    # Another period has to wait, instead of quietly getting this one.
    refused = editor.post(MARKET, json=MONTH)
    assert refused.status_code == 409
    assert "about the quarter is not finished" in refused.json()["detail"]
    finish(db, run["id"])
    assert editor.post(MARKET, json=MONTH).json()["period"] == "month"
    details = db.scalars(
        select(AuditLog.details)
        .where(AuditLog.action == "market_research_requested")
        .order_by(AuditLog.id)
    ).all()
    assert details == [{"period": "quarter"}, {"period": "month"}]


def test_older_research_is_kept(editor, db):
    ids = []
    for number in range(3):
        ids.insert(0, editor.post(MARKET, json=MONTH).json()["id"])
        finish(db, ids[0], [f"Finding {number}"])
    assert [run["id"] for run in editor.get(MARKET).json()] == ids
    first = editor.get(MARKET, params={"limit": 2}).json()
    rest = editor.get(MARKET, params={"before_id": first[-1]["id"]}).json()
    assert [run["id"] for run in first + rest] == ids
    oldest = editor.get(f"{URL}/runs/{ids[-1]}").json()
    assert [f["title"] for f in oldest["findings"]] == ["Finding 0"]


def test_competitor_research_is_not_in_the_market_list(editor, db, two_companies):
    db.add(
        ResearchRun(
            company_id=two_companies[0].id,
            kind=ResearchKind.COMPETITOR,
            requested_by_id=editor.user_id,
        )
    )
    db.commit()
    assert editor.get(MARKET).json() == []
    assert editor.post(MARKET, json=MONTH).status_code == 202


def test_an_incomplete_profile_stops_it(editor, db):
    db.execute(delete(Product))
    db.execute(update(BusinessProfile).values(target_market=None))
    db.commit()
    response = editor.post(MARKET, json=MONTH)
    assert response.status_code == 409
    assert response.json()["detail"].endswith("missing: target market, products.")
    assert editor.get(MARKET).json() == []


def test_switching_off_a_finding(editor, db):
    run_id = editor.post(MARKET, json=MONTH).json()["id"]
    finish(db, run_id)
    url = f"{URL}/runs/{run_id}"
    first, second = editor.get(url).json()["findings"]
    for is_used in (False, False, True):  # the same again changes nothing
        changed = editor.patch(
            f"{URL}/findings/{first['id']}", json={"is_used": is_used}
        )
        assert changed.json() == first | {"is_used": is_used}
        assert editor.get(url).json()["findings"] == [changed.json(), second]
    log = db.execute(
        select(AuditLog.action, AuditLog.details)
        .where(AuditLog.action.startswith("finding"))
        .order_by(AuditLog.id)
    ).all()
    assert log == [
        ("finding_switched_off", {"name": "One"}),
        ("finding_switched_on", {"name": "One"}),
    ]


@pytest.mark.parametrize("role", [*Role, None])
def test_who_may_run_and_read_research(editor, sign_in, two_companies, db, role):
    run_id = editor.post(MARKET, json=MONTH).json()["id"]
    finish(db, run_id)
    finding = editor.get(f"{URL}/runs/{run_id}").json()["findings"][0]
    client = sign_in(role, two_companies[0])
    can_read = 403 if role is None else 200
    assert client.get(MARKET).status_code == can_read
    assert client.get(f"{URL}/runs/{run_id}").status_code == can_read
    allowed = role in {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}
    changed = client.patch(f"{URL}/findings/{finding['id']}", json={"is_used": False})
    assert changed.status_code == (200 if allowed else 403)
    assert client.post(MARKET, json=MONTH).status_code == (202 if allowed else 403)


def test_another_company_cannot_reach_research(editor, sign_in, two_companies, db):
    run_id = editor.post(MARKET, json=MONTH).json()["id"]
    finish(db, run_id)
    finding = editor.get(f"{URL}/runs/{run_id}").json()["findings"][0]
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.get(MARKET).json() == []
    assert other.get(f"{URL}/runs/{run_id}").status_code == 404
    url = f"{URL}/findings/{finding['id']}"
    assert other.patch(url, json={"is_used": False}).status_code == 404
    assert editor.get(f"{URL}/runs/{run_id}").json()["findings"][0] == finding
    # Their own profile is empty, whatever the first company filled in.
    assert other.post(MARKET, json=MONTH).status_code == 409


# The workflow and the worker, with saved data


@pytest.fixture
def waiting(test_engine, storage_dir, monkeypatch):
    """Two companies that wait for research. Saved, and removed again."""
    monkeypatch.setattr(worker, "engine", test_engine)
    try:
        with Session(test_engine, expire_on_commit=False) as db:
            user = User(email="r@example.com", full_name="R", password_hash="x")
            companies = [Company(name="Gamma Bakery"), Company(name="Rival Shoes")]
            db.add_all([user, *companies])
            db.commit()
            for company, word in zip(companies, ("Gamma", "Rival"), strict=True):
                fill_profile(db, company, word)
            runs = [
                ResearchRun(
                    company_id=company.id,
                    kind=ResearchKind.MARKET,
                    period=ResearchPeriod.WEEK,
                    requested_by_id=user.id,
                )
                for company in companies
            ]
            db.add_all(runs)
            db.commit()
        yield runs
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


@pytest.fixture
def same_program(test_engine, monkeypatch):
    """Runs the workflow inside the test, so that parts can be replaced."""

    def run(run_id, company_id):
        return research_flow.answer(test_engine, run_id, company_id)

    monkeypatch.setattr(worker, "run_research", run)


@pytest.fixture
def saved(test_engine):
    def read():
        with Session(test_engine) as db:
            runs = db.scalars(select(ResearchRun).order_by(ResearchRun.id)).all()
            findings = db.scalars(
                select(ResearchFinding).order_by(ResearchFinding.id)
            ).all()
            db.expunge_all()
        return runs, findings

    return read


def answers(monkeypatch, *replies):
    """The AI gives these answers, one after the other. Returns what it was told."""
    told, replies = [], list(replies)

    def ask(task, facts):
        told.append(facts)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        findings = research_tasks.MarketFindings(findings=reply)
        return ai.Result(findings, "test-model", is_sample=False)

    monkeypatch.setattr(ai, "ask", ask)
    return told


def finding(title, **values):
    return {
        "category": "news",
        "title": title,
        "summary": "S",
        "relevance": "R",
        "source_url": "https://news.example/",
    } | values


def test_the_real_program_saves_samples(test_engine, waiting, saved, monkeypatch):
    monkeypatch.setenv("DB_NAME", test_engine.url.database)
    monkeypatch.setenv("AI_MODE", "mock")
    worker.do_waiting_work()
    runs, findings = saved()
    for run in runs:
        assert (run.status, run.error) == (ResearchStatus.READY, None)
        assert (run.model, run.is_sample) == ("mock", True)
        assert run.finished_at >= run.created_at
        assert "website" in run.gaps and "brand_voice" in run.gaps
        own = [f for f in findings if f.run_id == run.id]
        assert tuple(f.category for f in own) == research_tasks.MARKET
        assert [f.position for f in own] == [1, 2, 3, 4, 5, 6]
        assert {f.company_id for f in own} == {run.company_id}
        assert all(f.is_used and f.source_url is None for f in own)
    assert "over one week" in findings[0].summary
    assert "Gamma" in findings[0].summary and "Rival" not in findings[0].summary
    worker.do_waiting_work()  # nothing is done twice
    assert len(saved()[1]) == len(findings)


def test_the_ai_is_told_only_about_its_own_company(
    test_engine, waiting, saved, same_program, monkeypatch
):
    with Session(test_engine) as db:
        for run, word in zip(waiting, ("Gamma", "Rival"), strict=True):
            document = Document(
                company_id=run.company_id,
                name=f"{word}.txt",
                kind=DocumentKind.TXT,
                size=1,
                status=DocumentStatus.READY,
                uploaded_by_id=run.requested_by_id,
            )
            db.add(document)
            db.flush()
            db.add_all(
                DocumentSection(
                    company_id=run.company_id,
                    document_id=document.id,
                    position=position,
                    location="Page 1",
                    text=f"{word} {text}",
                    is_used=is_used,
                    embedding=b"\0\0\x80\x3f",  # the number 1
                )
                for position, (text, is_used) in enumerate(
                    [("secret", True), ("wrong", False)], 1
                )
            )
        db.commit()
    monkeypatch.setattr(embeddings, "embed_question", lambda text: b"\0\0\x80\x3f")
    told = answers(monkeypatch, [finding("A")], [finding("B")])
    worker.do_waiting_work()
    first, second = told
    assert (first["company"], first["period"]) == ("Gamma Bakery", "week")
    assert first["products"] == [
        {"kind": "product", "name": "Gamma bread", "description": None}
    ]
    assert first["audiences"] == [{"name": "Gamma parents", "needs": "Gamma needs"}]
    assert first["objectives"] == ["Gamma objective"]
    assert first["marketing_goals"] == ["Gamma goal"]
    assert first["category"] == "Gamma category"
    # Once, although every question finds it, and without what is switched off.
    assert first["documents"] == [
        {"source": "Gamma.txt", "location": "Page 1", "text": "Gamma secret"}
    ]
    assert "Rival" not in str(first) and "Gamma" not in str(second)


def test_real_findings_need_a_source_and_come_once(
    waiting, saved, same_program, monkeypatch
):
    good = [
        finding("Kept"),
        finding("KEPT"),
        finding("No source", source_url=None),
        finding("Kept", category="trend", source_url=None, source_name="A book"),
    ]
    answers(monkeypatch, good, good)
    worker.do_waiting_work()
    runs, findings = saved()
    assert (runs[0].model, runs[0].is_sample) == ("test-model", False)
    mine = [f for f in findings if f.run_id == runs[0].id]
    assert [(f.position, f.category, f.title) for f in mine] == [
        (1, "news", "Kept"),
        (2, "trend", "Kept"),
    ]


def test_a_bad_answer_is_asked_for_once_more(waiting, saved, same_program, monkeypatch):
    unusable = [finding("No source", source_url=None)]
    # The first company: one bad answer. The second: two, the first in a wrong shape.
    told = answers(monkeypatch, unusable, [finding("Good")], [], unusable)
    worker.do_waiting_work()
    runs, findings = saved()
    assert [run.status for run in runs] == [ResearchStatus.READY, ResearchStatus.FAILED]
    assert "no usable answer" in runs[1].error
    assert runs[1].finished_at
    assert [f.title for f in findings] == ["Good"]
    assert len(told) == 4


def test_problems_are_explained(
    test_engine, waiting, saved, same_program, monkeypatch
):
    with test_engine.begin() as connection:
        connection.execute(
            delete(Product).where(Product.company_id == waiting[0].company_id)
        )
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    worker.do_waiting_work()
    runs, findings = saved()
    assert "not complete any more" in runs[0].error
    assert "not connected yet" in runs[1].error
    assert findings == []


def test_a_missing_search_model_is_explained(
    waiting, saved, same_program, monkeypatch
):
    def missing(*args):
        raise embeddings.ModelUnavailable("offline")

    monkeypatch.setattr(knowledge, "search", missing)
    worker.do_waiting_work()
    assert "needs the internet once" in saved()[0][0].error


def test_a_crash_or_slow_research_does_not_stop_the_worker(
    waiting, saved, monkeypatch
):
    def crash(*args, **kwargs):
        return subprocess.CompletedProcess(args, 1, stdout=b"", stderr=b"MemoryError")

    monkeypatch.setattr(subprocess, "run", crash)
    worker.do_waiting_work()
    assert ["stopped unexpectedly" in run.error for run in saved()[0]] == [True, True]


def test_slow_research_is_given_up(waiting, monkeypatch):
    monkeypatch.setattr(worker, "SECONDS_PER_RESEARCH", 0.01)
    assert "too long" in worker.run_research(0, 0)["error"]


def test_research_left_behind_by_a_crash_is_done_again(
    test_engine, waiting, saved, same_program
):
    with test_engine.begin() as connection:
        connection.execute(
            update(ResearchRun).values(status=ResearchStatus.RUNNING)
        )
    worker.do_waiting_work()
    runs, findings = saved()
    assert {run.status for run in runs} == {ResearchStatus.READY}
    assert len(findings) == 12


@pytest.mark.parametrize("change", ["removed", "given up"])
def test_a_late_answer_is_not_saved(
    test_engine, waiting, saved, same_program, monkeypatch, change
):
    real = ai.ask

    def ask(task, facts):
        with test_engine.begin() as connection:
            connection.execute(
                delete(ResearchRun)
                if change == "removed"
                else update(ResearchRun).values(status=ResearchStatus.FAILED)
            )
        return real(task, facts)

    monkeypatch.setattr(ai, "ask", ask)
    worker.do_waiting_work()
    runs, findings = saved()
    assert findings == []
    assert ResearchStatus.READY not in [run.status for run in runs]


def test_a_crash_after_saving_does_not_hide_the_findings(
    test_engine, waiting, saved, monkeypatch
):
    def save_then_crash(run_id, company_id):
        research_flow.run(test_engine, run_id, company_id)
        return {"error": "crashed"}

    monkeypatch.setattr(worker, "run_research", save_then_crash)
    worker.do_waiting_work()
    assert {(run.status, run.error) for run in saved()[0]} == {
        (ResearchStatus.READY, None)
    }


def test_research_does_not_wait_for_documents_that_cannot_be_read(
    test_engine, waiting, saved, same_program, monkeypatch
):
    with Session(test_engine) as db:
        db.add(
            Document(
                company_id=waiting[0].company_id,
                name="Website",
                kind=DocumentKind.WEBSITE,
                size=0,
                url="https://gamma.example/",
                uploaded_by_id=waiting[0].requested_by_id,
            )
        )
        db.commit()

    def missing(texts):
        raise embeddings.ModelUnavailable("offline")

    pauses = []
    monkeypatch.setattr(worker.time, "sleep", pauses.append)
    monkeypatch.setattr(worker, "read_website", lambda url, *_, **__: {"sections": [{"text": "x"}]})
    monkeypatch.setattr(worker, "embed_in_separate_program", missing)
    worker.do_waiting_work()
    assert {run.status for run in saved()[0]} == {ResearchStatus.READY}
    assert len(pauses) == 1


def test_a_run_of_another_company_is_never_filled(test_engine, waiting, saved):
    first, second = waiting
    with Session(test_engine) as db:
        db.execute(update(ResearchRun).values(status=ResearchStatus.RUNNING))
        db.commit()
    with pytest.raises(research_flow.ResearchFailed, match="removed"):
        research_flow.run(test_engine, first.id, second.company_id)
    assert saved()[1] == []


def test_nothing_is_sent_to_langsmith():
    code = (
        "import app.research_flow, langgraph.graph;"
        "from langsmith.utils import tracing_is_enabled as on; print(bool(on()))"
    )
    switched_on = dict.fromkeys(
        ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2"), "true"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=worker.Path(worker.__file__).parent,
        env=os.environ | switched_on,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "False", result.stderr


def test_the_backend_and_the_waiting_worker_stay_small():
    code = "import app.main, worker, sys; print('langgraph' in sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=worker.Path(worker.__file__).parent,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "False", result.stderr


def test_real_research_with_a_search(waiting, saved, same_program, monkeypatch):
    """The whole workflow with the real AI, whose answers come from here."""
    page = {
        "url": "https://news.example/rye",
        "title": "Rye",
        "published_on": "2027-01-12",
        "text": "Rye is back",
    }
    seen = []

    def ask(task, facts):
        seen.append(facts["web_pages"])
        one = {"category": "trend", "title": "Rye", "summary": "S", "relevance": "R"}
        made_up = one | {"title": "No", "source_url": "https://made.up.example"}
        findings = [one | {"source_url": page["url"]}, made_up]
        return ai.Result(task.answer(findings=findings), "gemini-test", False)

    monkeypatch.setattr(settings, "ai_mode", "gemini")
    monkeypatch.setattr(web_search, "find", lambda *args: [page])
    monkeypatch.setattr(ai, "ask", ask)
    worker.do_waiting_work()
    runs, findings = saved()
    assert all(run.status is ResearchStatus.READY for run in runs)
    assert not any(run.is_sample for run in runs) and seen[0] == [page]
    assert {row.title for row in findings} == {"Rye"}
    assert str(findings[0].published_on) == "2027-01-12"


def test_a_search_problem_is_explained(waiting, saved, same_program, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "gemini")
    worker.do_waiting_work()
    assert "TAVILY_API_KEY" in saved()[0][0].error
