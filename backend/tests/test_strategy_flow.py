"""The workflow that writes a strategy, and the worker that runs it."""

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

import worker
from app import ai, embeddings, knowledge, strategy_flow
from app.config import settings
from app.models import (
    Base,
    BrandGuidelines,
    Company,
    Competitor,
    Platform,
    PostType,
    Priority,
    Product,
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
    User,
)
from app.strategy_tasks import StrategyAnswer
from tests.test_research import SUGGESTED, fill_profile

SECTIONS = list(StrategySection)


def add_research(db, company_id, user_id, titles, **values):
    values = {
        "kind": ResearchKind.MARKET,
        "period": ResearchPeriod.WEEK,
        "status": ResearchStatus.READY,
        "is_sample": True,
    } | values
    run = ResearchRun(company_id=company_id, requested_by_id=user_id, **values)
    db.add(run)
    db.flush()
    rows = [
        ResearchFinding(
            company_id=company_id,
            run_id=run.id,
            position=position,
            category="trend",
            title=title,
            summary="S",
            relevance="R",
            is_used=not title.endswith("off"),
        )
        for position, title in enumerate(titles, 1)
    ]
    db.add_all(rows)
    db.commit()
    return run


@pytest.fixture
def waiting(test_engine, storage_dir, monkeypatch):
    """Two companies that wait for a strategy. Saved, and removed again."""
    monkeypatch.setattr(worker, "engine", test_engine)
    try:
        with Session(test_engine, expire_on_commit=False) as db:
            user = User(email="s@example.com", full_name="S", password_hash="x")
            companies = [Company(name="Gamma Bakery"), Company(name="Rival Shoes")]
            db.add_all([user, *companies])
            db.commit()
            rows = []
            for company, word in zip(companies, ("Gamma", "Rival"), strict=True):
                fill_profile(db, company, word)
                titles = [f"{word} trend", f"{word} off"]
                add_research(db, company.id, user.id, titles)
                rows.append(
                    Strategy(company_id=company.id, months=3, requested_by_id=user.id)
                )
            db.add_all(rows)
            db.commit()
        yield rows
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


@pytest.fixture
def same_program(test_engine, monkeypatch):
    """Runs the workflow inside the test, so that parts can be replaced."""
    monkeypatch.setattr(
        worker, "run_strategy", lambda *ids: strategy_flow.answer(test_engine, *ids)
    )


@pytest.fixture
def saved(test_engine):
    def read():
        with Session(test_engine) as db:
            strategies = db.scalars(select(Strategy).order_by(Strategy.id)).all()
            items = db.scalars(select(StrategyItem).order_by(StrategyItem.id)).all()
            db.expunge_all()
        return strategies, items

    return read


def item(section, title="Title", evidence=("profile-about",)):
    return {
        "section": section,
        "title": title,
        "text": "T",
        "reasoning": "R",
        "evidence": list(evidence),
    }


def full(**values):
    return [item(section, **values) for section in SECTIONS]


def answers(monkeypatch, *replies):
    """The AI gives these items, one answer after the other."""
    told, replies = [], list(replies)

    def ask(task, facts):
        told.append(facts)
        answer = StrategyAnswer(title="Plan", summary="Sum", items=replies.pop(0))
        return ai.Result(answer, "test-model", is_sample=False)

    monkeypatch.setattr(ai, "ask", ask)
    return told


def test_the_real_program_saves_a_sample_draft(
    test_engine, waiting, saved, monkeypatch
):
    monkeypatch.setenv("DB_NAME", test_engine.url.database)
    monkeypatch.setenv("AI_MODE", "mock")
    worker.do_waiting_work()
    strategies, items = saved()
    for row, word, other in zip(
        strategies, ("Gamma", "Rival"), ("Rival", "Gamma"), strict=True
    ):
        # A draft: the AI never sends it for review or approves it.
        assert (row.status, row.error) == (StrategyStatus.DRAFT, None)
        assert (row.model, row.is_sample) == ("mock", True)
        assert row.title == "Sample strategy for 3 months"
        assert "not real advice" in row.summary
        assert "brand_voice" in row.gaps and "competitor_research" in row.gaps
        own = [i for i in items if i.strategy_id == row.id]
        assert [i.section for i in own] == SECTIONS
        assert [i.position for i in own] == [1, 2, 3, 4, 5, 6]
        assert {i.company_id for i in own} == {row.company_id}
        assert all("ample" in i.text and i.reasoning and i.evidence for i in own)
        assert other not in str([i.evidence for i in own])
    worker.do_waiting_work()  # nothing is done twice
    assert len(saved()[1]) == len(items) == 12


def test_what_the_ai_is_told(test_engine, waiting, saved, same_program, monkeypatch):
    mine = waiting[0]
    ids = (mine.company_id, mine.requested_by_id)
    with Session(test_engine) as db:
        add_research(db, *ids, ["Newer week"])
        add_research(db, *ids, ["Quarter"], period=ResearchPeriod.QUARTER)
        add_research(db, *ids, ["Failed"], status=ResearchStatus.FAILED)
        delta = Competitor(company_id=mine.company_id, name="Delta", notes="Near")
        maybe = Competitor(
            company_id=mine.company_id, name="Maybe", is_confirmed=False
        )
        db.add_all([delta, maybe])
        db.add(BrandGuidelines(company_id=mine.company_id, voice="Warm"))
        db.flush()
        kind = {"kind": ResearchKind.COMPETITOR, "period": None}
        add_research(db, *ids, ["Old launch"], competitor_id=delta.id, **kind)
        add_research(db, *ids, ["Launch", "Is off"], competitor_id=delta.id, **kind)
        delta_id = delta.id
    section = knowledge_section("Prices.pdf", "Page 2", "Bread costs 40")
    monkeypatch.setattr(
        knowledge,
        "search",
        lambda db, *_: [section] if db.company_id == mine.company_id else [],
    )
    told = answers(monkeypatch, full(evidence=["document-1", "profile-brand"]), full())
    worker.do_waiting_work()
    first, second = told
    assert (first["company"], first["months"]) == ("Gamma Bakery", 3)
    assert first["brand"]["voice"] == "Warm"
    # The newest of each period, without what failed or was switched off.
    titles = [(f["period"], f["title"]) for f in first["market_findings"]]
    assert titles == [("week", "Newer week"), ("quarter", "Quarter")]
    (competitor,) = first["competitors"]
    assert (competitor["name"], competitor["notes"]) == ("Delta", "Near")
    assert [f["title"] for f in competitor["findings"]] == ["Launch"]
    labels = {(s["kind"], s["label"]) for s in first["sources"]}
    assert {
        ("profile", "marketing_goals"),
        ("profile", "brand"),
        ("document", "Prices.pdf, Page 2"),
        ("finding", "Quarter"),
        ("competitor", "Delta"),
        ("competitor", "Delta: Launch"),
    } <= labels
    assert f"competitor-{delta_id}" in {s["id"] for s in first["sources"]}
    assert "previous_strategy" not in first
    assert "Rival" not in str(first)
    assert not any(word in str(second) for word in ("Gamma", "Delta", "Bread"))

    strategies, items = saved()
    assert "competitor_research" not in strategies[0].gaps
    assert "competitor_research" in strategies[1].gaps
    assert items[0].evidence == [
        {"kind": "document", "label": "Prices.pdf, Page 2"},
        {"kind": "profile", "label": "brand"},
    ]


def knowledge_section(name, location, text):
    return type(
        "Section",
        (),
        {"id": 1, "document_name": name, "location": location, "text": text},
    )


def test_invented_evidence_is_left_out(waiting, saved, same_program, monkeypatch):
    theirs = "finding-999999"
    mixed = [
        item("business", "Invented", [theirs]),
        item("business", "None", []),
        *reversed(full(evidence=["profile-about", theirs, "profile-about"])),
        item("growth", "TITLE"),
        item("growth", "Second"),
    ]
    answers(monkeypatch, mixed, full())
    worker.do_waiting_work()
    strategies, items = saved()
    mine = [i for i in items if i.strategy_id == strategies[0].id]
    assert [(i.section, i.title) for i in mine] == [
        ("growth", "Title"),
        ("growth", "Second"),
        *[(section, "Title") for section in SECTIONS[1:]],
    ]
    assert all(i.evidence == [{"kind": "profile", "label": "about"}] for i in mine)
    assert (strategies[0].model, strategies[0].is_sample) == ("test-model", False)


def test_a_bad_answer_is_asked_for_once_more(waiting, saved, same_program, monkeypatch):
    unproven = full(evidence=["profile-invented"])
    # The first company: one bad answer. The second: two, one without a section.
    told = answers(monkeypatch, unproven, full(), full()[1:], unproven)
    worker.do_waiting_work()
    strategies, items = saved()
    assert [s.status for s in strategies] == [
        StrategyStatus.DRAFT,
        StrategyStatus.FAILED,
    ]
    assert "no usable answer" in strategies[1].error
    assert {i.strategy_id for i in items} == {strategies[0].id}
    assert len(told) == 4


@pytest.mark.parametrize(
    "old_status",
    [
        (StrategyStatus.REVISION_REQUESTED, StrategyStatus.REPLACED),
        (StrategyStatus.APPROVED, StrategyStatus.APPROVED),
    ],
)
def test_a_new_version_from_a_request_for_changes(
    test_engine, waiting, saved, same_program, monkeypatch, old_status
):
    told = answers(monkeypatch, full(title="First idea"), full(), full())
    worker.do_waiting_work()
    old = waiting[0]
    with Session(test_engine) as db:
        db.add_all(
            StrategyReview(
                company_id=old.company_id,
                strategy_id=old.id,
                strategy_version=1,
                action=ReviewAction.REVISION_REQUESTED,
                comment=comment,
                user_id=old.requested_by_id,
            )
            for comment in ("Earlier", "Add prices")
        )
        db.add(
            Strategy(
                company_id=old.company_id,
                months=1,
                based_on_id=old.id,
                requested_by_id=old.requested_by_id,
            )
        )
        db.commit()
    with test_engine.begin() as connection:
        connection.execute(
            update(Strategy).where(Strategy.id == old.id).values(status=old_status[0])
        )
    worker.do_waiting_work()
    assert told[2]["requested_changes"] == "Add prices"
    previous = told[2]["previous_strategy"]
    assert (previous["title"], len(previous["items"])) == ("Plan", 6)
    assert previous["items"][0]["title"] == "First idea"
    assert saved()[0][2].status is StrategyStatus.DRAFT
    # The old one is closed only when a person had asked for changes.
    assert saved()[0][0].status is old_status[1]


def test_problems_are_explained(
    test_engine, waiting, saved, same_program, monkeypatch
):
    first, second = (row.company_id for row in waiting)
    with test_engine.begin() as connection:
        connection.execute(delete(Product).where(Product.company_id == first))
        connection.execute(
            update(ResearchRun)
            .where(ResearchRun.company_id == second)
            .values(status=ResearchStatus.FAILED)
        )
    worker.do_waiting_work()
    strategies, items = saved()
    assert "not complete any more" in strategies[0].error
    assert strategies[1].error == strategy_flow.NO_RESEARCH
    assert items == []


def test_samples_are_not_used_with_the_real_ai(
    test_engine, waiting, saved, same_program, monkeypatch
):
    mine = waiting[0]
    ids = (mine.company_id, mine.requested_by_id)
    with Session(test_engine) as db:
        add_research(db, *ids, ["Real"], period=ResearchPeriod.MONTH, is_sample=False)
        add_research(db, *ids, ["Newer sample"], period=ResearchPeriod.MONTH)
        db.add(Competitor(company_id=mine.company_id, name="Fake", is_sample=True))
        db.commit()
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    told = answers(monkeypatch, full())
    worker.do_waiting_work()
    assert [f["title"] for f in told[0]["market_findings"]] == ["Real"]
    assert told[0]["competitors"] == []
    # The other company has only samples, so there is nothing to write from.
    assert saved()[0][1].error == strategy_flow.NO_RESEARCH


def test_the_real_ai_is_still_refused(waiting, saved, same_program, monkeypatch):
    monkeypatch.setattr(strategy_flow, "latest_research", lambda *_: [0])
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    worker.do_waiting_work()
    assert all("not connected yet" in s.error for s in saved()[0])


def test_a_missing_search_model_is_explained(waiting, saved, same_program, monkeypatch):
    def missing(*args):
        raise embeddings.ModelUnavailable("offline")

    monkeypatch.setattr(knowledge, "search", missing)
    worker.do_waiting_work()
    assert "needs the internet once" in saved()[0][0].error


def test_a_slow_or_crashed_program_is_explained(waiting, saved, monkeypatch):
    monkeypatch.setattr(worker, "SECONDS_PER_STRATEGY", 0.01)
    worker.do_waiting_work()
    for strategy in saved()[0]:
        assert strategy.status is StrategyStatus.FAILED
        assert "too long" in strategy.error


def test_a_strategy_left_behind_by_a_crash_is_written_again(
    test_engine, waiting, saved, same_program
):
    with test_engine.begin() as connection:
        connection.execute(update(Strategy).values(status=StrategyStatus.WRITING))
    worker.do_waiting_work()
    strategies, items = saved()
    assert {s.status for s in strategies} == {StrategyStatus.DRAFT}
    assert len(items) == 12


@pytest.mark.parametrize("change", ["removed", "given up"])
def test_a_late_answer_is_not_saved(
    test_engine, waiting, saved, same_program, monkeypatch, change
):
    real = ai.ask

    def ask(task, facts):
        with test_engine.begin() as connection:
            connection.execute(
                delete(Strategy)
                if change == "removed"
                else update(Strategy).values(status=StrategyStatus.FAILED)
            )
        return real(task, facts)

    monkeypatch.setattr(ai, "ask", ask)
    worker.do_waiting_work()
    strategies, items = saved()
    assert items == []
    assert StrategyStatus.DRAFT not in [s.status for s in strategies]


def test_a_crash_after_saving_does_not_hide_the_draft(
    test_engine, waiting, saved, monkeypatch
):
    def save_then_crash(*ids):
        strategy_flow.run(test_engine, *ids)
        return {"error": "crashed"}

    monkeypatch.setattr(worker, "run_strategy", save_then_crash)
    worker.do_waiting_work()
    assert {(s.status, s.error) for s in saved()[0]} == {(StrategyStatus.DRAFT, None)}


def test_a_strategy_of_another_company_is_never_written(test_engine, waiting, saved):
    first, second = waiting
    with pytest.raises(strategy_flow.ResearchFailed, match="removed"):
        strategy_flow.run(test_engine, first.id, second.company_id)
    assert saved()[1] == []


# For whom, why, where and how


def test_it_is_saved_with_the_strategy(waiting, saved, same_program, monkeypatch):
    reply = full()
    reply[2] |= SUGGESTED | {"period": "Weeks 1 to 4", "top_rank": 1}
    answers(monkeypatch, reply, full())
    worker.do_waiting_work()
    items = [i for i in saved()[1] if i.strategy_id == waiting[0].id]
    best = next(i for i in items if i.top_rank == 1)
    assert best.section == SECTIONS[2]
    assert (best.platform, best.post_type) == (Platform.FACEBOOK, PostType.VIDEO)
    assert (best.priority, best.period) == (Priority.HIGH, "Weeks 1 to 4")
    assert sorted(i.top_rank for i in items if i.top_rank) == [1, 2, 3, 4, 5]
