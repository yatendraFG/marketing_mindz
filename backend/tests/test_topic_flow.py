"""The workflow that writes topics, and the worker that runs it."""

from datetime import date, time, timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

import worker
from app import ai, planning, topic_flow
from app.config import settings
from app.models import (
    Base,
    Company,
    Product,
    ResearchStatus,
    ReviewAction,
    Strategy,
    StrategyItem,
    StrategyStatus,
    Topic,
    TopicKind,
    TopicPlan,
    TopicReview,
    TopicStatus,
    User,
)
from app.planning import weeks_of
from app.topic_tasks import TopicsAnswer, TopicText
from tests.test_research import SUGGESTED, fill_profile
from tests.test_strategy_flow import add_research

FEBRUARY = date(2027, 2, 1)  # starts on a Monday, and has exactly four weeks
TODAY = date(2027, 1, 15)
P = ResearchStatus
S = TopicStatus


# The days


def days(week):
    return [day.day for day in week.days]


def test_the_weeks_of_a_complete_month():
    weeks = weeks_of(FEBRUARY, TODAY, 3)
    assert [days(week) for week in weeks] == [
        list(range(start, start + 7)) for start in (1, 8, 15, 22)
    ]
    assert [week.topics for week in weeks] == [3, 3, 3, 3]


def test_the_days_after_today_and_incomplete_weeks():
    weeks = weeks_of(date(2027, 1, 1), TODAY, 5)  # today is a Friday
    assert [days(week) for week in weeks] == [
        [16, 17],
        [18, 19, 20, 21, 22, 23, 24],
        [25, 26, 27, 28, 29, 30, 31],
    ]
    assert [week.topics for week in weeks] == [2, 5, 5]
    assert weeks_of(date(2027, 1, 1), date(2027, 1, 31), 5) == []
    # Never more topics than days.
    for per_week in (2, 3, 5):
        for month in range(1, 13):
            for week in weeks_of(date(2027, month, 1), TODAY, per_week):
                assert 1 <= week.topics <= len(week.days)


def test_the_next_month():
    assert planning.next_month(date(2026, 12, 1)) == date(2027, 1, 1)
    assert planning.next_month(date(2027, 1, 31)) == FEBRUARY


def test_today_depends_on_where_the_company_is(new_app_session, two_companies, db):
    found = []
    for company, zone in zip(
        two_companies, ("Pacific/Kiritimati", "Pacific/Pago_Pago"), strict=True
    ):
        company.time_zone = zone
        db.commit()
        with new_app_session() as session:
            session.enter_company(company.id)
            found.append(planning.company_today(session))
    assert found[0] - found[1] == timedelta(days=1)  # 25 hours apart


# The workflow and the worker, with saved data


@pytest.fixture
def waiting(test_engine, storage_dir, monkeypatch):
    """Two companies that wait for topics. Saved, and removed again."""
    monkeypatch.setattr(worker, "engine", test_engine)
    monkeypatch.setattr(planning, "company_today", lambda db: TODAY)
    try:
        with Session(test_engine, expire_on_commit=False) as db:
            user = User(email="t@example.com", full_name="T", password_hash="x")
            companies = [Company(name="Gamma Bakery"), Company(name="Rival Shoes")]
            db.add_all([user, *companies])
            db.commit()
            plans = []
            for company, word in zip(companies, ("Gamma", "Rival"), strict=True):
                fill_profile(db, company, word)
                add_research(db, company.id, user.id, [f"{word} trend", f"{word} off"])
                strategy = Strategy(
                    company_id=company.id,
                    months=3,
                    status=StrategyStatus.APPROVED,
                    title=f"{word} plan",
                    summary="Sum",
                    is_sample=True,
                    requested_by_id=user.id,
                )
                db.add(strategy)
                db.flush()
                db.add(
                    StrategyItem(
                        company_id=company.id,
                        strategy_id=strategy.id,
                        position=1,
                        section="campaign",
                        title=f"{word} campaign",
                        text="T",
                        reasoning="R",
                    )
                )
                plans.append(
                    TopicPlan(
                        company_id=company.id,
                        month=FEBRUARY,
                        per_week=2,
                        strategy_id=strategy.id,
                        requested_by_id=user.id,
                    )
                )
            db.add_all(plans)
            db.commit()
        yield plans
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


@pytest.fixture
def same_program(test_engine, monkeypatch):
    """Runs the workflow inside the test, so that parts can be replaced."""
    monkeypatch.setattr(
        worker, "run_topics", lambda *args: topic_flow.answer(test_engine, *args)
    )


@pytest.fixture
def saved(test_engine):
    def read():
        with Session(test_engine) as db:
            plans = db.scalars(select(TopicPlan).order_by(TopicPlan.id)).all()
            topics = db.scalars(select(Topic).order_by(Topic.id)).all()
            db.expunge_all()
        return plans, topics

    return read


def topic(day, title=None, evidence=("profile-about",), **values):
    return {
        "planned_on": FEBRUARY.replace(day=day),
        "kind": "event",
        "title": title or f"Topic {day}",
        "text": "T",
        "reasoning": "R",
        "evidence": list(evidence),
    } | values


def full(**values):
    return [topic(day, **values) for day in (1, 4, 8, 11, 15, 18, 22, 25)]


def answers(monkeypatch, *replies):
    """The AI gives these topics, one answer after the other."""
    told, replies = [], list(replies)

    def ask(task, facts):
        told.append(facts)
        reply = replies.pop(0)
        answer = (
            TopicText(**reply)
            if isinstance(reply, dict)
            else TopicsAnswer(topics=reply)
        )
        return ai.Result(answer, "test-model", is_sample=False)

    monkeypatch.setattr(ai, "ask", ask)
    return told


def again(test_engine, plan, **values):
    """A person asked for changes to the first topic, and the AI gets it back."""
    with Session(test_engine) as db:
        first = db.scalar(
            select(Topic).where(Topic.plan_id == plan.id).order_by(Topic.id).limit(1)
        )
        db.add_all(
            TopicReview(
                company_id=plan.company_id,
                topic_id=first.id,
                topic_version=1,
                action=ReviewAction.REVISION_REQUESTED,
                comment=comment,
                user_id=plan.requested_by_id,
            )
            for comment in ("Earlier", "Add prices")
        )
        first.status = S.WAITING
        for name, value in values.items():
            setattr(first, name, value)
        db.commit()
        return first.id


def test_the_real_program_saves_samples(test_engine, waiting, saved, monkeypatch):
    monkeypatch.setenv("DB_NAME", test_engine.url.database)
    monkeypatch.setenv("AI_MODE", "mock")
    month = planning.next_month(date.today() + timedelta(days=1))  # always ahead
    with test_engine.begin() as connection:
        connection.execute(update(TopicPlan).values(month=month))
    worker.do_waiting_work()
    plans, topics = saved()
    wanted = sum(week.topics for week in weeks_of(month, TODAY, 2))
    for plan, other in zip(plans, ("Rival", "Gamma"), strict=True):
        assert (plan.status, plan.error) == (P.READY, None)
        assert (plan.model, plan.is_sample) == ("mock", True)
        assert plan.finished_at and "brand_voice" in plan.gaps
        own = [t for t in topics if t.plan_id == plan.id]
        assert len(own) == wanted
        assert {t.kind for t in own} == set(TopicKind)
        # Always in review: the AI approves nothing.
        assert {t.status for t in own} == {S.IN_REVIEW}
        assert {t.company_id for t in own} == {plan.company_id}
        assert {t.strategy_id for t in own} == {plan.strategy_id}
        assert all(t.is_sample and "sample text" in t.text for t in own)
        assert all(t.evidence and t.added_by_id is None for t in own)
        assert {(t.planned_on.year, t.planned_on.month) for t in own} == {
            (month.year, month.month)
        }
        assert other not in str([t.evidence for t in own])

    # The same program writes one topic again.
    topic_id = again(test_engine, waiting[0])
    worker.do_waiting_work()
    _, after = saved()
    assert len(after) == len(topics)
    changed = next(t for t in after if t.id == topic_id)
    assert (changed.status, changed.error) == (S.IN_REVIEW, None)
    assert changed.title.endswith("written again")
    assert changed.planned_on == topics[0].planned_on
    assert changed.version > topics[0].version


def test_what_the_ai_is_told(test_engine, waiting, saved, same_program, monkeypatch):
    plan = waiting[0]
    with Session(test_engine) as db:
        for day, title in ((date(2027, 2, 3), "Known"), (date(2027, 3, 1), "March")):
            db.add(
                Topic(
                    company_id=plan.company_id,
                    added_by_id=plan.requested_by_id,
                    strategy_id=plan.strategy_id,
                    planned_on=day,
                    kind="event",
                    title=title,
                    text="T",
                    reasoning="R",
                    is_sample=False,
                    status=S.REJECTED,
                )
            )
        db.commit()
    told = answers(monkeypatch, full(), full())
    worker.do_waiting_work()
    first, second = told
    assert first["company"] == "Gamma Bakery"
    assert first["strategy"]["title"] == "Gamma plan"
    assert [f["title"] for f in first["market_findings"]] == ["Gamma trend"]
    assert first["known_topics"] == ["Known"]
    assert first["weeks"][0]["days"][0] == "2027-02-01"
    assert [week["topics"] for week in first["weeks"]] == [2, 2, 2, 2]
    labels = {(s["kind"], s["label"]) for s in first["sources"]}
    assert {("strategy", "Gamma campaign"), ("finding", "Gamma trend")} <= labels
    assert "Rival" not in str(first) and "Gamma" not in str(second)


def test_a_month_is_only_filled_up(
    test_engine, waiting, saved, same_program, monkeypatch
):
    told = answers(monkeypatch, full(), full(), full(title="Extra"))
    worker.do_waiting_work()
    plan = waiting[0]
    with test_engine.begin() as connection:
        mine = Topic.company_id == plan.company_id
        connection.execute(
            update(Topic).where(mine, Topic.title == "Topic 11").values(status="rejected")
        )
        connection.execute(update(TopicPlan).values(status=P.WAITING))
    worker.do_waiting_work()
    plans, topics = saved()
    # Only the week of the rejected topic has room, and the others are not touched.
    assert told[2]["weeks"] == [
        {"days": [f"2027-02-{day:02}" for day in range(8, 15)], "topics": 1}
    ]
    assert [t.planned_on.day for t in topics if t.title == "Extra"] == [8]
    assert len(topics) == 17
    # The other company's month is full, so its AI is not even asked.
    assert plans[1].error == planning.MONTH_IS_FULL
    assert len(told) == 3


def test_only_usable_topics_are_kept(waiting, saved, same_program, monkeypatch):
    mixed = [
        topic(2, "No evidence", ["finding-999999"]),
        topic(1, "Other month", planned_on=date(2027, 3, 1)),
        *full(evidence=["profile-about", "invented", "profile-about"])[::-1],
        topic(12, "TOPIC 1"),
        topic(3, "One too many"),
    ]
    answers(monkeypatch, mixed, full())
    worker.do_waiting_work()
    plans, topics = saved()
    mine = [t for t in topics if t.plan_id == plans[0].id]
    assert [t.title for t in mine] == [t["title"] for t in full()]
    known = [{"kind": "profile", "label": "about"}]
    assert all(t.evidence == known for t in mine)
    assert plans[0].error is None
    assert not any(t.is_sample for t in mine)


def test_too_few_topics_are_asked_for_once_more(
    waiting, saved, same_program, monkeypatch
):
    # The first company: too few, twice. The second: nothing usable, twice.
    unusable = full(evidence=[])
    told = answers(monkeypatch, full()[:2], full()[:5], unusable, unusable)
    worker.do_waiting_work()
    plans, topics = saved()
    assert [plan.status for plan in plans] == [P.READY, P.FAILED]
    assert plans[0].error == "Only 5 of 8 topics from the AI could be used."
    assert "no usable answer" in plans[1].error
    assert len(topics) == 5 and len(told) == 4


def test_one_topic_again(test_engine, waiting, saved, same_program, monkeypatch):
    new = topic(20, "Better", ["profile-products", "invented"], kind="product")
    told = answers(monkeypatch, full(), full(), new)
    worker.do_waiting_work()
    before = saved()[1]
    topic_id = again(test_engine, waiting[0])
    worker.do_waiting_work()
    assert told[2]["requested_changes"] == "Add prices"
    assert told[2]["topic"]["title"] == "Topic 1"
    after = saved()[1]
    changed = next(t for t in after if t.id == topic_id)
    assert (changed.title, changed.kind) == ("Better", TopicKind.PRODUCT)
    assert changed.status is S.IN_REVIEW
    assert changed.evidence == [{"kind": "profile", "label": "products"}]
    assert changed.planned_on == before[0].planned_on  # people choose the day
    assert [t.title for t in after if t.id != topic_id] == [
        t.title for t in before if t.id != topic_id
    ]


def test_a_failed_new_version_goes_back_to_the_people(
    test_engine, waiting, saved, same_program, monkeypatch
):
    bad = topic(1, evidence=[])
    answers(monkeypatch, full(), full(), bad, bad)
    worker.do_waiting_work()
    topic_id = again(test_engine, waiting[0])
    worker.do_waiting_work()
    changed = next(t for t in saved()[1] if t.id == topic_id)
    assert (changed.status, changed.title) == (S.REVISION_REQUESTED, "Topic 1")
    assert "no usable answer" in changed.error


def test_problems_are_explained(
    test_engine, waiting, saved, same_program, monkeypatch
):
    first, second = waiting
    with test_engine.begin() as connection:
        connection.execute(delete(Product).where(Product.company_id == first.company_id))
        connection.execute(
            update(TopicPlan)
            .where(TopicPlan.id == second.id)
            .values(month=date(2026, 12, 1))
        )
    worker.do_waiting_work()
    plans, topics = saved()
    assert "not complete any more" in plans[0].error
    assert "no days left" in plans[1].error
    assert topics == []


def test_samples_are_not_used_with_the_real_ai(
    test_engine, waiting, saved, same_program, monkeypatch
):
    with test_engine.begin() as connection:
        connection.execute(
            update(Strategy)
            .where(Strategy.id == waiting[1].strategy_id)
            .values(is_sample=False)
        )
    monkeypatch.setattr(settings, "ai_mode", "anthropic")
    worker.do_waiting_work()
    plans, _ = saved()
    assert plans[0].error == topic_flow.SAMPLE_STRATEGY
    assert "not connected yet" in plans[1].error


def test_a_slow_program_is_explained(test_engine, waiting, saved, monkeypatch):
    monkeypatch.setattr(worker, "SECONDS_PER_TOPICS", 0.01)
    worker.do_waiting_work()
    assert all(p.status is P.FAILED and "too long" in p.error for p in saved()[0])


def test_work_left_behind_by_a_crash_is_done_again(
    test_engine, waiting, saved, same_program
):
    with test_engine.begin() as connection:
        connection.execute(update(TopicPlan).values(status=P.RUNNING))
    worker.do_waiting_work()
    plans, topics = saved()
    assert {plan.status for plan in plans} == {P.READY}
    assert len(topics) == 16
    again(test_engine, waiting[0], status=S.WRITING)
    worker.do_waiting_work()
    assert {t.status for t in saved()[1]} == {S.IN_REVIEW}


def test_a_late_answer_is_not_saved(
    test_engine, waiting, saved, same_program, monkeypatch
):
    real = ai.ask

    def ask(task, facts):
        with test_engine.begin() as connection:
            connection.execute(update(TopicPlan).values(status=P.FAILED))
            connection.execute(update(Topic).values(status=S.REVISION_REQUESTED))
        return real(task, facts)

    worker.do_waiting_work()
    before = saved()[1]
    topic_id = again(test_engine, waiting[0])
    with test_engine.begin() as connection:
        connection.execute(
            update(TopicPlan)
            .where(TopicPlan.id == waiting[1].id)
            .values(status=P.WAITING)
        )
    monkeypatch.setattr(ai, "ask", ask)
    worker.do_waiting_work()
    after = saved()[1]
    assert len(after) == len(before)
    assert next(t for t in after if t.id == topic_id).title == before[0].title


def test_another_companys_work_is_never_done(test_engine, waiting, saved, same_program):
    first, second = waiting
    with pytest.raises(topic_flow.ResearchFailed, match="removed"):
        topic_flow.write_plan(test_engine, first.id, second.company_id)
    worker.do_waiting_work()
    topics = saved()[1]
    with pytest.raises(topic_flow.ResearchFailed, match="removed"):
        topic_flow.write_again(test_engine, topics[0].id, second.company_id)


# For whom, why, where and how


def test_it_is_saved_with_the_topics(waiting, saved, same_program, monkeypatch):
    reply = full(**SUGGESTED, planned_time="18:30:00Z")
    told = answers(monkeypatch, reply, full())
    worker.do_waiting_work()
    topic = saved()[1][0]
    assert {name: getattr(topic, name) for name in SUGGESTED} == SUGGESTED
    assert topic.planned_time == time(18, 30)
    assert "top_rank" in told[0]["strategy"]["items"][0]
