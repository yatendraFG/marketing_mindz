"""Background work, in its own program: reads the documents that are waiting.

    .\\venv\\Scripts\\python.exe backend\\worker.py

When it is not running, documents simply stay "waiting". Stop it with Ctrl+C.
"""

import json
import logging
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError

from app import storage
from app.database import engine
from app.embeddings import ModelUnavailable, embed_in_separate_program
from app.models import Document, DocumentKind, DocumentSection, DocumentStatus
from app.tenancy import ALL_COMPANIES, CompanySession

SECONDS_BETWEEN_CHECKS = 5
SECONDS_PER_FILE = 120
SECONDS_WITHOUT_MODEL = 60

logger = logging.getLogger("worker")


@contextmanager
def only_worker():
    """True for one worker at a time. MySQL frees the lock if we crash."""
    name = f"worker:{engine.url.database}"[:64]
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
    module = "app.extraction"
    try:
        result = subprocess.run(
            [sys.executable, "-W", "ignore", "-m", module, str(path), kind.value],
            cwd=Path(__file__).parent,
            env=os.environ | {"PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            timeout=SECONDS_PER_FILE,
        )
        answer = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {"error": "Reading this file took too long. Try a smaller file."}
    except ValueError:  # it ended without an answer
        logger.warning("Extraction ended with code %s", result.returncode)
        return {"error": "This file could not be read. It may be damaged."}
    if result.stderr:
        logger.info("Extraction: %s", result.stderr.decode(errors="replace")[-200:])
    return answer


def _next_document() -> tuple[int, int] | None:
    """Looks across all companies, and returns only a document and its company."""
    with CompanySession(engine) as db:
        return db.execute(
            select(Document.id, Document.company_id)
            .where(Document.status == DocumentStatus.WAITING)
            .order_by(Document.id)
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
        answer = read_file(
            storage.path_of(company_id, document.storage_key), document.kind
        )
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
        db.execute(
            delete(DocumentSection).where(DocumentSection.document_id == document_id)
        )
        db.add_all(
            DocumentSection(
                document_id=document_id, position=position, embedding=vector, **section
            )
            for position, (section, vector) in enumerate(
                zip(sections, vectors, strict=True), 1
            )
        )
        document.error = answer.get("error")
        document.status = (
            DocumentStatus.FAILED if document.error else DocumentStatus.READY
        )
        db.commit()
        # No names or texts here: the log must not contain private data.
        logger.info(
            "Document %s: %s, %s sections", document_id, document.status, len(sections)
        )


def read_waiting_documents() -> None:
    try:
        with only_worker() as allowed:
            if not allowed:
                logger.info("Another worker is busy")
                return
            # Only we may read now, so these were left behind by a crash.
            with CompanySession(engine) as db:
                db.execute(
                    update(Document)
                    .where(Document.status == DocumentStatus.READING)
                    .values(status=DocumentStatus.WAITING),
                    execution_options=ALL_COMPANIES | {"synchronize_session": False},
                )
                db.commit()
            while found := _next_document():
                read_document(*found)
    except ModelUnavailable as error:
        # Nothing is wrong with the document, so it waits for the next try.
        logger.warning("No search model (%s). Is the internet on?", error)
        time.sleep(SECONDS_WITHOUT_MODEL)
    except SQLAlchemyError as error:
        # Tried again at the next check. The type alone leaks no details.
        logger.warning("MySQL problem: %s", type(error).__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S"
    )
    logging.getLogger("apscheduler").setLevel(logging.ERROR)
    scheduler = BlockingScheduler()
    scheduler.add_job(
        read_waiting_documents,
        "interval",
        seconds=SECONDS_BETWEEN_CHECKS,
        coalesce=True,
    )
    logger.info("Worker started. Stop it with Ctrl+C.")
    try:
        read_waiting_documents()
        scheduler.start()
    except KeyboardInterrupt:
        logger.info("Worker stopped.")


if __name__ == "__main__":
    main()
