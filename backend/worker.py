"""Background work, in its own program: reads the documents and websites that are
waiting, does the research that was asked for, writes business reports, strategies,
topics and content, and publishes the posts that are due.

    .\\venv\\Scripts\\python.exe backend\\worker.py

When it is not running, all of this simply stays "waiting", but posts miss their
time. Stop it with Ctrl+C.
"""

import json
import logging
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError

from app import post_numbers, publisher, storage
from app.database import engine
from app.embeddings import ModelUnavailable, embed_in_separate_program
from app.models import (
    BusinessReport,
    Competitor,
    CompetitorSection,
    Content,
    ContentStatus,
    Document,
    DocumentKind,
    DocumentSection,
    DocumentStatus,
    ResearchRun,
    ResearchStatus,
    Strategy,
    StrategyStatus,
    Topic,
    TopicPlan,
    TopicStatus,
    utc_now,
)
from app.tenancy import ALL_COMPANIES, CompanySession
from app.website import MAX_PAGES

SECONDS_BETWEEN_CHECKS = 5
MINUTES_BETWEEN_NUMBERS = 10  # each post is asked about only twice a day
SECONDS_PER_FILE = 120
SECONDS_PER_WEBSITE = 240  # website.py itself stops after 150, with what it has
SECONDS_PER_RESEARCH = 300
SECONDS_PER_REPORT = 300
SECONDS_PER_STRATEGY = 300
SECONDS_PER_TOPICS = 360  # two answers, and each is checked
SECONDS_PER_CONTENT = 360
PAGES_PER_COMPETITOR = 10
SECTIONS_AT_ONCE = 200
SECONDS_WITHOUT_MODEL = 60

logger = logging.getLogger("worker")


@contextmanager
def only_worker(job: str = "worker"):
    """True for one worker at a time. MySQL frees the lock if we crash."""
    name = f"{job}:{engine.url.database}"[:64]
    with engine.connect() as connection:
        locked = connection.scalar(select(func.get_lock(name, 0))) == 1
        try:
            yield locked
        finally:
            if locked:
                connection.scalar(select(func.release_lock(name)))


def read_file(path: Path, kind: DocumentKind) -> dict:
    """Runs extraction.py. Returns {"sections": [...]} or {"error": "..."}."""
    if not path.is_file():
        return {"error": "The file is missing on the server PC."}
    return _run(
        ["app.extraction", str(path), kind.value],
        SECONDS_PER_FILE,
        too_slow="Reading this file took too long. Try a smaller file.",
        crashed="This file could not be read. It may be damaged.",
    )


def read_website(url: str, max_pages: int = MAX_PAGES, articles: bool = False) -> dict:
    """Runs website.py. The answer is like the one of read_file()."""
    return _run(
        ["app.website", url, str(max_pages), *(["articles"] if articles else [])],
        SECONDS_PER_WEBSITE,
        too_slow="This website is too slow to read.",
        crashed="This website could not be read.",
    )


def run_research(run_id: int, company_id: int) -> dict:
    """Runs research_flow.py, which saves the findings itself."""
    return _run(
        ["app.research_flow", str(run_id), str(company_id)],
        SECONDS_PER_RESEARCH,
        too_slow="The research took too long. Please start it again.",
        crashed="The research stopped unexpectedly. Please start it again.",
    )


def run_report(report_id: int, company_id: int) -> dict:
    """Runs business_flow.py, which saves the report itself."""
    return _run(
        ["app.business_flow", str(report_id), str(company_id)],
        SECONDS_PER_REPORT,
        too_slow="Writing the report took too long. Please start it again.",
        crashed="Writing the report stopped unexpectedly. Please start it again.",
    )


def run_strategy(strategy_id: int, company_id: int) -> dict:
    """Runs strategy_flow.py, which saves the draft itself."""
    return _run(
        ["app.strategy_flow", str(strategy_id), str(company_id)],
        SECONDS_PER_STRATEGY,
        too_slow="Writing the strategy took too long. Please start it again.",
        crashed="Writing the strategy stopped unexpectedly. Please start it again.",
    )


def run_topics(what: str, row_id: int, company_id: int) -> dict:
    """Runs topic_flow.py for a "plan" or one "topic". It saves the topics itself."""
    return _run(
        ["app.topic_flow", what, str(row_id), str(company_id)],
        SECONDS_PER_TOPICS,
        too_slow="Writing took too long. Please try again.",
        crashed="Writing stopped unexpectedly. Please try again.",
    )


def run_content(content_id: int, company_id: int) -> dict:
    """Runs content_flow.py, which saves the draft itself."""
    return _run(
        ["app.content_flow", str(content_id), str(company_id)],
        SECONDS_PER_CONTENT,
        too_slow="Writing took too long. Please try again.",
        crashed="Writing stopped unexpectedly. Please try again.",
    )


def _run(command: list[str], seconds: float, too_slow: str, crashed: str) -> dict:
    try:
        result = subprocess.run(
            [sys.executable, "-W", "ignore", "-m", *command],
            cwd=Path(__file__).parent,
            env=os.environ | {"PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            timeout=seconds,
        )
        answer = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {"error": too_slow}
    except ValueError:  # it ended without an answer
        logger.warning("%s ended with code %s", command[0], result.returncode)
        return {"error": crashed}
    if result.stderr:
        logger.info("%s: %s", command[0], result.stderr.decode(errors="replace")[-200:])
    return answer


def _next(
    model: type[Document]
    | type[ResearchRun]
    | type[BusinessReport]
    | type[Strategy]
    | type[TopicPlan]
    | type[Topic]
    | type[Content],
) -> tuple[int, int] | None:
    """Looks across all companies, and returns only an ID and its company."""
    with CompanySession(engine) as db:
        return db.execute(
            select(model.id, model.company_id)
            .where(model.status == "waiting")
            .order_by(model.id)
            .limit(1),
            execution_options=ALL_COMPANIES,
        ).one_or_none()


def read_document(document_id: int, company_id: int) -> None:
    """From here on, the session can only reach this company's data."""
    with CompanySession(engine, expire_on_commit=False) as db:
        db.enter_company(company_id)
        document = db.get(Document, document_id)
        if document is None:
            return
        document.status = DocumentStatus.READING
        db.commit()
        if document.kind is DocumentKind.WEBSITE:
            # Articles too, because they are good topics for posts.
            answer = read_website(document.url, articles=True)
        else:
            path = storage.path_of(company_id, document.storage_key)
            answer = read_file(path, document.kind)
        sections = answer.get("sections", [])
        texts = [section["text"] for section in sections]
        vectors = embed_in_separate_program(texts) if texts else []

        # The user may have removed the document in the meantime.
        document = db.scalar(
            select(Document)
            .where(Document.id == document_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if document is None:
            return
        document.error = answer.get("error")
        document.status = DocumentStatus.READY
        old = db.execute(
            select(DocumentSection.text, DocumentSection.is_used).where(
                DocumentSection.document_id == document_id
            )
        ).all()
        if document.error and old:
            # The website worked before, so its text is better than nothing.
            document.error = (
                f"The last try did not work, so this is older text. {document.error}"
            )
        elif document.error:
            document.status = DocumentStatus.FAILED
        else:
            _replace_sections(db, document_id, sections, vectors, old)
        db.commit()
        # No names or texts here: the log must not contain private data.
        logger.info(
            "Document %s: %s, %s sections", document_id, document.status, len(sections)
        )


def _replace_sections(db, document_id, sections, vectors, old) -> None:
    # What a user has switched off stays off when the website is read again.
    switched_off = {text for text, is_used in old if not is_used}
    db.execute(
        delete(DocumentSection).where(DocumentSection.document_id == document_id)
    )
    db.add_all(
        DocumentSection(
            document_id=document_id,
            position=position,
            embedding=vector,
            is_used=section["text"] not in switched_off,
            **section,
        )
        for position, (section, vector) in enumerate(
            zip(sections, vectors, strict=True), 1
        )
    )


def read_competitor(competitor_id: int, company_id: int) -> str | None:
    """Reads their website, if they have one. Returns what went wrong."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        url = db.scalar(select(Competitor.website).where(Competitor.id == competitor_id))
    if not url:
        return None
    answer = read_website(url, PAGES_PER_COMPETITOR, articles=True)
    of_this_competitor = CompetitorSection.competitor_id == competitor_id
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        now = db.scalar(
            select(Competitor.website)
            .where(Competitor.id == competitor_id)
            .with_for_update()
        )
        if now != url:  # removed or changed in the meantime
            return None
        if error := answer.get("error"):
            has_old_text = db.scalar(
                select(CompetitorSection.id).where(of_this_competitor).limit(1)
            )
            older = " Older text from it was used." if has_old_text else ""
            return f"The competitor's website could not be read. {error}{older}"
        db.execute(delete(CompetitorSection).where(of_this_competitor))
        db.add_all(
            CompetitorSection(competitor_id=competitor_id, position=position, **section)
            for position, section in enumerate(answer["sections"], 1)
        )
        db.commit()
    return None


def prepare_competitor_search() -> None:
    """Gives the search what it needs to find new text of competitors."""
    missing = CompetitorSection.embedding.is_(None)
    while True:
        with CompanySession(engine) as db:
            company_id = db.scalar(
                select(CompetitorSection.company_id).where(missing).limit(1),
                execution_options=ALL_COMPANIES,
            )
            if company_id is None:
                return
            db.enter_company(company_id)
            rows = db.execute(
                select(CompetitorSection.id, CompetitorSection.text)
                .where(missing)
                .order_by(CompetitorSection.id)
                .limit(SECTIONS_AT_ONCE)
            ).all()
        vectors = embed_in_separate_program([row.text for row in rows])
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            for row, vector in zip(rows, vectors, strict=True):
                # Nothing happens to text that was removed in the meantime.
                db.execute(
                    update(CompetitorSection)
                    .where(CompetitorSection.id == row.id)
                    .values(embedding=vector)
                )
            db.commit()


def do_research(run_id: int, company_id: int) -> None:
    """From here on, the session can only reach this company's data."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        run = db.get(ResearchRun, run_id)
        if run is None:
            return
        run.status = ResearchStatus.RUNNING
        run.error = None
        competitor_id = run.competitor_id
        db.commit()
    if competitor_id and (problem := read_competitor(competitor_id, company_id)):
        # The research goes on without it, and says so.
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            db.execute(
                update(ResearchRun)
                .where(ResearchRun.id == run_id)
                .values(error=problem[:500])
            )
            db.commit()
    error = run_research(run_id, company_id).get("error")
    if error:
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            run = db.scalar(
                select(ResearchRun).where(ResearchRun.id == run_id).with_for_update()
            )
            # It may have been removed, or saved just before the program stopped.
            if run is not None and run.status is ResearchStatus.RUNNING:
                run.status = ResearchStatus.FAILED
                run.error = error
                run.finished_at = utc_now()
                db.commit()
    logger.info("Research %s: %s", run_id, "failed" if error else "ready")


def write_report(report_id: int, company_id: int) -> None:
    """From here on, the session can only reach this company's data."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        report = db.get(BusinessReport, report_id)
        if report is None:
            return
        report.status = ResearchStatus.RUNNING
        db.commit()
    error = run_report(report_id, company_id).get("error")
    if error:
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            report = db.scalar(
                select(BusinessReport)
                .where(BusinessReport.id == report_id)
                .with_for_update()
            )
            # It may have been saved just before the program stopped.
            if report is not None and report.status is ResearchStatus.RUNNING:
                report.status = ResearchStatus.FAILED
                report.error = error
                report.finished_at = utc_now()
                db.commit()
    logger.info("Business report %s: %s", report_id, "failed" if error else "ready")


def write_strategy(strategy_id: int, company_id: int) -> None:
    """From here on, the session can only reach this company's data."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        strategy = db.get(Strategy, strategy_id)
        if strategy is None:
            return
        strategy.status = StrategyStatus.WRITING
        db.commit()
    error = run_strategy(strategy_id, company_id).get("error")
    if error:
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            strategy = db.scalar(
                select(Strategy).where(Strategy.id == strategy_id).with_for_update()
            )
            # It may have been removed, or saved just before the program stopped.
            if strategy is not None and strategy.status is StrategyStatus.WRITING:
                strategy.status = StrategyStatus.FAILED
                strategy.error = error
                db.commit()
    logger.info("Strategy %s: %s", strategy_id, "failed" if error else "draft")


def write_topics(plan_id: int, company_id: int) -> None:
    """From here on, the session can only reach this company's data."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        plan = db.get(TopicPlan, plan_id)
        if plan is None:
            return
        plan.status = ResearchStatus.RUNNING
        db.commit()
    error = run_topics("plan", plan_id, company_id).get("error")
    if error:
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            plan = db.scalar(
                select(TopicPlan).where(TopicPlan.id == plan_id).with_for_update()
            )
            # It may have been removed, or saved just before the program stopped.
            if plan is not None and plan.status is ResearchStatus.RUNNING:
                plan.status = ResearchStatus.FAILED
                plan.error = error
                plan.finished_at = utc_now()
                db.commit()
    logger.info("Topic plan %s: %s", plan_id, "failed" if error else "ready")


def write_topic_again(topic_id: int, company_id: int) -> None:
    """When it does not work, the topic goes back to the people, with the reason."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        topic = db.get(Topic, topic_id)
        if topic is None:
            return
        topic.status = TopicStatus.WRITING
        db.commit()
    error = run_topics("topic", topic_id, company_id).get("error")
    if error:
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            topic = db.scalar(
                select(Topic).where(Topic.id == topic_id).with_for_update()
            )
            if topic is not None and topic.status is TopicStatus.WRITING:
                topic.status = TopicStatus.REVISION_REQUESTED
                topic.error = error
                db.commit()
    logger.info("Topic %s: %s", topic_id, "failed" if error else "written again")


def write_content(content_id: int, company_id: int) -> None:
    """When it does not work, an older text stays, with the reason."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        content = db.get(Content, content_id)
        if content is None:
            return
        content.status = ContentStatus.WRITING
        db.commit()
    error = run_content(content_id, company_id).get("error")
    if error:
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            content = db.scalar(
                select(Content).where(Content.id == content_id).with_for_update()
            )
            # It may have been removed, or saved just before the program stopped.
            if content is not None and content.status is ContentStatus.WRITING:
                has_text = content.is_sample is not None
                content.status = ContentStatus.DRAFT if has_text else ContentStatus.FAILED
                content.error = error
                db.commit()
    logger.info("Content %s: %s", content_id, "failed" if error else "draft")


def _pick_up_leftovers() -> None:
    """Only one worker works at a time, so these were left behind by a crash."""
    with CompanySession(engine) as db:
        for model, busy in (
            (Document, DocumentStatus.READING),
            (ResearchRun, ResearchStatus.RUNNING),
            (BusinessReport, ResearchStatus.RUNNING),
            (Strategy, StrategyStatus.WRITING),
            (TopicPlan, ResearchStatus.RUNNING),
            (Topic, TopicStatus.WRITING),
            (Content, ContentStatus.WRITING),
        ):
            db.execute(
                update(model).where(model.status == busy).values(status="waiting"),
                execution_options=ALL_COMPANIES | {"synchronize_session": False},
            )
        db.commit()


def do_waiting_work() -> None:
    pause = 0
    try:
        with only_worker() as allowed:
            if not allowed:
                logger.info("Another worker is busy")
                return
            _pick_up_leftovers()
            # Documents first, because the research uses them.
            try:
                while found := _next(Document):
                    read_document(*found)
            except ModelUnavailable as error:
                # Nothing is wrong with the document, so it waits for the next try.
                logger.warning("No search model (%s). Is the internet on?", error)
                pause = SECONDS_WITHOUT_MODEL
            while found := _next(ResearchRun):
                do_research(*found)
            while found := _next(BusinessReport):
                write_report(*found)
            while found := _next(Strategy):
                write_strategy(*found)
            while found := _next(TopicPlan):
                write_topics(*found)
            while found := _next(Topic):
                write_topic_again(*found)
            while found := _next(Content):
                write_content(*found)
            # Last, because nothing waits for it.
            try:
                prepare_competitor_search()
            except ModelUnavailable as error:
                logger.warning("No search model (%s). Is the internet on?", error)
                pause = SECONDS_WITHOUT_MODEL
    except SQLAlchemyError as error:
        # Tried again at the next check. The type alone leaks no details.
        logger.warning("MySQL problem: %s", type(error).__name__)
    if pause:
        time.sleep(pause)


def publish_waiting_posts() -> None:
    """Runs beside the other work, because a post cannot wait for it."""
    try:
        publisher.publish_due(engine, only_worker("publisher"))
    except SQLAlchemyError as error:
        logger.warning("MySQL problem: %s", type(error).__name__)


def update_post_numbers() -> None:
    try:
        with only_worker("numbers") as allowed:
            if allowed:
                post_numbers.update(engine)
    except SQLAlchemyError as error:
        logger.warning("MySQL problem: %s", type(error).__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S"
    )
    logging.getLogger("apscheduler").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    scheduler = BlockingScheduler()
    scheduler.add_job(
        do_waiting_work,
        "interval",
        next_run_time=datetime.now(),
        seconds=SECONDS_BETWEEN_CHECKS,
        coalesce=True,
    )
    scheduler.add_job(
        publish_waiting_posts,
        "interval",
        seconds=SECONDS_BETWEEN_CHECKS,
        coalesce=True,
        next_run_time=datetime.now(),
    )
    scheduler.add_job(
        update_post_numbers,
        "interval",
        minutes=MINUTES_BETWEEN_NUMBERS,
        coalesce=True,
        next_run_time=datetime.now(),
    )
    logger.info("Worker started. Stop it with Ctrl+C.")
    try:
        scheduler.start()
    except KeyboardInterrupt:
        logger.info("Worker stopped.")


if __name__ == "__main__":
    main()
