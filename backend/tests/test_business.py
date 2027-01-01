"""Business reports: the API, the program that writes them, the worker and downloads."""

import io
import json
from datetime import date

import pytest
from docx import Document as WordFile
from openpyxl import load_workbook
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

import worker
from app import ai, business, business_flow, business_numbers, embeddings, knowledge
from app.business_tasks import ReportAnswer
from app.config import settings
from app.models import (
    AuditLog,
    Base,
    BusinessImport,
    BusinessMetric,
    BusinessPoint,
    BusinessReport,
    Company,
    InsightKind,
    ResearchPeriod,
    ResearchStatus,
    Role,
    Strategy,
    User,
)
from app.strategy_flow import company_knowledge, strategy_facts
from app.tenancy import CompanySession
from tests.test_research import fill_profile
from tests.test_strategy_flow import add_research

URL = "/api/business"
TODAY = date(2026, 12, 15)
TABLE = (
    "Date,Product,Sales,Complaints\n"
    "2026-09-01,Bread,800,5\n"
    "2026-10-01,Bread,900,4\n"
    "2026-10-01,Cake,100,\n"
    "2026-11-01,Bread,1200,1\n"
    "2026-11-01,Cake,50,1\n"
    "Total,,3050,11\n"
)
SALES = {"column": 2, "name": "Sales", "how": "total", "better": "more"}
COMPLAINTS = {"column": 3, "name": "Complaints", "how": "total", "better": "less"}
CHOICES = {"date": 0, "day_first": True, "group": 1, "metrics": [SALES, COMPLAINTS]}


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr("app.planning.company_today", lambda db: TODAY)


@pytest.fixture
def manager(sign_in, two_companies):
    return sign_in(Role.MARKETING_MANAGER, two_companies[0])


def send(client, table=TABLE, name="sales.csv", **changes):
    choices = json.dumps(CHOICES | changes)
    return client.post(
        f"{URL}/imports", params={"name": name, "choices": choices}, content=table
    )


def metrics(client, period="month"):
    answer = client.get(URL, params={"period": period}).json()
    return {metric["name"]: metric for metric in answer["metrics"]}


# Tables


def test_from_the_preview_to_the_numbers(manager, db, storage_dir):
    found = manager.post(f"{URL}/preview", params={"name": "a.csv"}, content=TABLE)
    assert found.status_code == 200
    assert [c["kind"] for c in found.json()["columns"]] == [
        *("date", "text", "number", "number")
    ]
    assert db.scalar(select(func.count(BusinessPoint.id))) == 0

    added = send(manager)
    assert added.status_code == 201, added.text
    assert added.json()["metrics"] == ["Complaints", "Sales"]
    assert added.json()["notes"] == [
        "1 rows without a readable date, such as a total at the end"
    ]
    assert (added.json()["first_day"], added.json()["last_day"]) == (
        *("2026-09-01", "2026-11-01"),
    )
    sales = metrics(manager)["Sales"]
    assert (sales["current"]["value"], sales["previous"]) == (1250, 1000)
    assert (sales["percent"], sales["streak"], sales["is_good"]) == (25.0, 2, True)
    assert sales["groups"][0]["name"] == "Bread"
    complaints = metrics(manager)["Complaints"]
    assert (complaints["change"], complaints["is_good"]) == (-2, True)
    # The file itself is not kept.
    assert [path for path in storage_dir.rglob("*") if path.is_file()] == []
    actions = db.scalars(select(AuditLog.action)).all()
    assert "business_numbers_added" in actions


def test_a_newer_table_replaces_the_same_days(manager, db):
    send(manager)
    newer = "Date,Product,sales\n2026-10-01,Bread,500\n2026-11-01,Bread,600\n"
    only_sales = [SALES | {"name": " sales "}]
    assert send(manager, newer, "newer.csv", metrics=only_sales).status_code == 201
    sales = metrics(manager)["Sales"]  # still the same number, and its first name
    assert [p["value"] for p in sales["points"]] == [800, 500, 600]
    assert metrics(manager)["Complaints"]["current"]["value"] == 2
    newest, oldest = manager.get(f"{URL}/imports").json()
    assert (newest["metrics"], oldest["metrics"]) == (["Sales"], ["Complaints", "Sales"])

    # Removing it does not bring the older numbers back.
    assert manager.delete(f"{URL}/imports/{newest['id']}").status_code == 204
    assert [p["value"] for p in metrics(manager)["Sales"]["points"]] == [800]
    manager.delete(f"{URL}/imports/{oldest['id']}")
    assert metrics(manager) == {}
    assert db.scalar(select(func.count(BusinessMetric.id))) == 0


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"metrics": []}, "at least 1"),
        ({"date": 2}, "every column only once"),
        ({"date": 99}, "less than 30"),
        ({"metrics": [SALES | {"how": "guess"}]}, "total"),
    ],
)
def test_wrong_choices(manager, changes, words):
    answer = send(manager, **changes)
    assert answer.status_code == 422
    assert words in answer.json()["detail"][0]["message"]


@pytest.mark.parametrize(
    ("table", "name", "changes", "words"),
    [
        ("", "a.csv", {}, "empty"),
        (TABLE, "a.pdf", {}, "CSV or XLSX"),
        (TABLE, "a.xlsx", {}, "not a valid .xlsx"),
        ("one\ntwo\n", "a.csv", {}, "No table was found"),
        (TABLE, "a.csv", {"date": 1, "group": None}, "No numbers with a day"),
        (TABLE, "a.csv", {"metrics": [SALES, COMPLAINTS | {"column": 9}]}, "Complaints"),
        (TABLE, "a.csv", {"metrics": [SALES, COMPLAINTS | {"name": "SALES"}]}, "own name"),
    ],
)
def test_tables_that_are_refused(manager, db, storage_dir, table, name, changes, words):
    answer = send(manager, table, name, **changes)
    assert answer.status_code == 400
    assert words in answer.json()["detail"]
    assert db.scalar(select(func.count(BusinessPoint.id))) == 0
    assert [path for path in storage_dir.rglob("*") if path.is_file()] == []


def test_limits(manager, monkeypatch):
    monkeypatch.setattr(business, "MAX_METRICS", 1)
    assert send(manager).status_code == 409
    monkeypatch.setattr(business, "MAX_METRICS", 20)
    monkeypatch.setattr(business, "MAX_COMPANY_POINTS", 3)
    assert send(manager).status_code == 409
    monkeypatch.setattr(business, "MAX_BYTES", 10)
    assert send(manager).status_code == 413
    assert metrics(manager) == {}


def test_companies_and_roles(manager, sign_in, two_companies):
    added = send(manager).json()
    rival = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert metrics(rival) == {}
    assert rival.get(f"{URL}/imports").json() == []
    assert rival.delete(f"{URL}/imports/{added['id']}").status_code == 404
    assert rival.get(f"{URL}/file").status_code == 404
    send(rival, "Date,Product,Sales\n2026-10-01,Shoes,6\n2026-11-01,Shoes,7\n", metrics=[SALES])
    assert metrics(rival)["Sales"]["current"]["value"] == 7
    assert metrics(manager)["Sales"]["current"]["value"] == 1250
    viewer = sign_in(Role.VIEWER, two_companies[0])
    assert metrics(viewer)["Sales"]["percent"] == 25.0
    assert send(viewer).status_code == 403


def test_numbers_as_an_excel_file(manager):
    table = TABLE.replace("Bread", "=1+1")
    send(manager, table, metrics=[SALES | {"name": "=HYPERLINK(1)"}])
    answer = manager.get(f"{URL}/file", params={"period": "month"})
    assert answer.status_code == 200
    assert 'filename="numbers-month-2026-12-15.xlsx"' in answer.headers["content-disposition"]
    book = load_workbook(io.BytesIO(answer.content))
    row = list(book["Overview"].values)[1]
    assert row[:6] == ("=HYPERLINK(1)", "November 2026", 1250, 1000, 25, "Yes")
    assert book["Overview"]["A2"].data_type == "s"  # not a formula
    assert list(book["Number 1"].values)[3][:2] == ("November 2026", 1250)
    assert len(book["Number 1"]._charts) == 1


# Reports


def test_asking_for_a_report(manager, sign_in, two_companies, db):
    month = {"period": "month"}
    refused = manager.post(f"{URL}/reports", json=month)
    assert (refused.status_code, "Still missing" in refused.text) == (409, True)
    fill_profile(db, two_companies[0])
    first = manager.post(f"{URL}/reports", json=month)
    assert (first.status_code, first.json()["status"]) == (202, "waiting")
    again = manager.post(f"{URL}/reports", json=month)
    assert again.json()["id"] == first.json()["id"]
    other = manager.post(f"{URL}/reports", json={"period": "week"})
    assert (other.status_code, "about the month" in other.text) == (409, True)
    path = f"{URL}/reports/{first.json()['id']}"
    assert manager.get(f"{path}/file").status_code == 409
    rival = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert rival.get(path).status_code == 404
    assert rival.get(f"{path}/file").status_code == 404
    assert rival.get(f"{URL}/reports").json() == []


def insight(kind="change", text="T", evidence=("number",), **values):
    return {
        "kind": kind,
        "title": "Title",
        "text": text,
        "evidence": list(evidence),
    } | values


@pytest.fixture
def waiting(test_engine, storage_dir, monkeypatch):
    """Two companies that wait for a report. Saved, and removed again."""
    monkeypatch.setenv("DB_NAME", test_engine.url.database)  # for the program
    monkeypatch.setattr(worker, "engine", test_engine)
    monkeypatch.setattr(knowledge, "search", lambda *_, **__: [])
    try:
        with Session(test_engine, expire_on_commit=False) as db:
            user = User(email="b@example.com", full_name="B", password_hash="x")
            companies = [Company(name="Gamma Bakery"), Company(name="Rival Shoes")]
            db.add_all([user, *companies])
            db.commit()
            reports = []
            for company, word, factor in zip(
                companies, ("Gamma", "Rival"), (1, 7), strict=True
            ):
                fill_profile(db, company, word)
                add_research(db, company.id, user.id, [f"{word} trend", f"{word} off"])
                metric = BusinessMetric(
                    company_id=company.id, name=f"{word} sales", how="total", better="more"
                )
                table = BusinessImport(
                    company_id=company.id,
                    file_name="a.csv",
                    first_day=date(2026, 9, 1),
                    last_day=date(2026, 11, 1),
                    uploaded_by_id=user.id,
                )
                db.add_all([metric, table])
                db.flush()
                db.add_all(
                    BusinessPoint(
                        company_id=company.id,
                        import_id=table.id,
                        metric_id=metric.id,
                        day=date(2026, month, 1),
                        total=total * factor,
                        cells=1,
                    )
                    for month, total in ((9, 800), (10, 1000), (11, 1250))
                )
                reports.append(
                    BusinessReport(
                        company_id=company.id,
                        period=ResearchPeriod.MONTH,
                        requested_by_id=user.id,
                    )
                )
            db.add_all(reports)
            db.commit()
        yield reports
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


@pytest.fixture
def same_program(test_engine, monkeypatch):
    monkeypatch.setattr(
        worker, "run_report", lambda *ids: business_flow.answer(test_engine, *ids)
    )


@pytest.fixture
def saved(test_engine):
    def read():
        with Session(test_engine) as db:
            rows = db.scalars(select(BusinessReport).order_by(BusinessReport.id)).all()
            db.expunge_all()
        return rows

    return read


def answers(monkeypatch, *replies):
    """The AI gives these insights, one answer after the other."""
    told, replies = [], list(replies)

    def ask(task, facts, *_):
        told.append(facts)
        ids = {one["kind"]: one["id"] for one in facts["sources"]}
        names = {"number": "numbers", "rival": "competitor"}
        insights, summary = replies.pop(0), "In short."
        if isinstance(insights, tuple):
            insights, summary = insights
        insights = [
            one | {"evidence": [ids.get(names.get(e, e), e) for e in one["evidence"]]}
            for one in insights
        ]
        answer = ReportAnswer(summary=summary, insights=insights)
        return ai.Result(answer, "real-ai", is_sample=False)

    monkeypatch.setattr(ai, "ask", ask)
    return told


def test_the_worker_writes_sample_reports(waiting, saved):
    """In the real, separate program."""
    worker.do_waiting_work()
    gamma, rival = saved()
    assert gamma.status is ResearchStatus.READY, gamma.error
    assert gamma.is_sample and gamma.summary.startswith("This is sample text")
    # Nothing is known about a competitor, so the report does not speak of one.
    kinds = [one["kind"] for one in gamma.insights]
    assert kinds == [kind for kind in InsightKind if kind != "competitor"]
    assert gamma.numbers[0]["name"] == "Gamma sales"
    assert rival.numbers[0]["name"] == "Rival sales"
    assert "Rival" not in json.dumps([gamma.insights, gamma.numbers])
    assert "competitor_research" in gamma.gaps


def test_what_the_ai_is_told(waiting, same_program, saved, monkeypatch):
    told = answers(monkeypatch, *[[insight()]] * 2)
    worker.do_waiting_work()
    [number] = told[0]["business_numbers"]
    assert (number["value"], number["month_before"]) == ("1250", "1000")
    assert (number["change_in_percent"], number["times_in_a_row"]) == ("25", 2)
    assert told[0]["period"] == "month"
    assert "Gamma trend" in str(told[0]) and "Gamma off" not in str(told[0])
    assert "Rival" not in str(told[0])
    evidence = saved()[0].insights[0]["evidence"]
    assert evidence == [{"kind": "numbers", "label": "Gamma sales"}]


@pytest.mark.parametrize(
    "bad",
    [
        insight(text="Sales went up by 40%."),
        insight(text="About 1,300 in a month."),
        insight(title="12 new customers"),
        insight(action="Sell 500 more"),
        insight(evidence=["number-999999"]),
        insight(evidence=[]),
        insight(kind="competitor"),  # a number says nothing about a competitor
        insight(kind="event"),
    ],
)
def test_what_cannot_be_checked_is_left_out(waiting, same_program, saved, monkeypatch, bad):
    good = insight(text="Up by 25% to 1,250 in November 2026. Try 3 ideas.")
    answers(monkeypatch, [bad, good], [bad], [bad])
    worker.do_waiting_work()
    gamma, rival = saved()
    assert [one["text"] for one in gamma.insights] == [good["text"]]
    assert (rival.status, rival.summary) == (ResearchStatus.FAILED, None)
    assert "no usable answer" in rival.error


def test_a_summary_with_an_invented_number(waiting, same_program, saved, monkeypatch):
    wrong = ([insight()], "Sales will reach 9,999.")
    told = answers(monkeypatch, wrong, [insight()], wrong, wrong)
    worker.do_waiting_work()
    assert len(told) == 4
    gamma, rival = saved()
    assert gamma.summary == "In short."
    assert rival.status is ResearchStatus.FAILED


def test_percentages_may_be_rounded():
    facts = {
        "business_numbers": [
            {"change_in_percent": "-12.6", "change_in_percent_since_last_year": None}
        ]
    }
    known = business_flow.known_numbers(facts)
    assert not business_flow.has_invented_number("Down 12.6%, so about 13%", known)
    assert business_flow.has_invented_number("Down 12%", known)
    assert business_flow.has_invented_number("0.5 points", known)


def test_nothing_to_report_about(test_engine, waiting, same_program, saved, monkeypatch):
    monkeypatch.setattr(business_numbers, "for_ai", lambda *_: [])
    monkeypatch.setattr("app.strategy_flow.latest_research", lambda *_: [])
    worker.do_waiting_work()
    assert {row.error for row in saved()} == {business_flow.NOTHING_TO_SAY}


@pytest.mark.parametrize("problem", ["slow", "crash", "no model"])
def test_problems_are_told(waiting, saved, same_program, monkeypatch, problem):
    if problem == "no model":

        def search(*_):
            raise embeddings.ModelUnavailable("x")

        monkeypatch.setattr(knowledge, "search", search)
    else:
        code = "import time; time.sleep(9)" if problem == "slow" else "raise SystemExit(3)"
        monkeypatch.setattr(
            worker,
            "run_report",
            lambda *_: worker._run(["timeit", "-n1", "-r1", code], 2, "slow", "crash"),
        )
    worker.do_waiting_work()
    words = {"no model": "could not be searched"}.get(problem, problem)
    assert all(words in row.error for row in saved())


def test_work_of_a_crash_is_done_again(test_engine, waiting, same_program, saved):
    with Session(test_engine) as db:
        db.get(BusinessReport, waiting[0].id).status = ResearchStatus.RUNNING
        db.commit()
    worker.do_waiting_work()
    assert {row.status for row in saved()} == {ResearchStatus.READY}


def test_strategies_know_the_numbers_but_topics_do_not(test_engine, waiting):
    with CompanySession(test_engine) as db:
        db.enter_company(waiting[0].company_id)
        facts, sources = strategy_facts(db, Strategy(months=3))
        assert facts["business_numbers"][0]["value"] == "1250"
        assert "numbers" in {one["kind"] for one in sources.values()}
        facts, sources = company_knowledge(db)  # what topics and posts get
        assert "1250" not in json.dumps([facts, sources], default=str)


def test_a_report_as_a_word_file(manager, two_companies, db):
    send(manager)
    numbers = list(metrics(manager).values())
    evidence = [{"kind": "numbers", "label": "Sales"}]
    report = BusinessReport(
        company_id=two_companies[0].id,
        period=ResearchPeriod.MONTH,
        status=ResearchStatus.READY,
        summary="A good month.\x0b",
        insights=[insight(text="More bread", action="Bake", evidence=evidence)],
        numbers=numbers,
        is_sample=True,
        requested_by_id=manager.user_id,
        finished_at=business_flow.utc_now(),
    )
    db.add(report)
    db.commit()
    shown = manager.get(f"{URL}/reports/{report.id}").json()
    assert shown["insights"][0]["evidence"] == evidence
    answer = manager.get(f"{URL}/reports/{report.id}/file")
    assert answer.status_code == 200
    file = WordFile(io.BytesIO(answer.content))
    text = "\n".join(paragraph.text for paragraph in file.paragraphs)
    for words in (
        *("Monthly business report", "First,", "SAMPLE", "A good month."),
        *("What to do: Bake", "Based on: Your numbers: Sales", "Nothing found"),
    ):
        assert words in text
    cells = [[cell.text for cell in row.cells] for row in file.tables[0].rows]
    assert ["Sales", "November 2026", "1,250", "1,000", "+25.0%"] in cells
