"""Reads the company's website, and finds the parts of its documents and website
that fit a question.

Later, the AI gets its facts about a company from search() as well. The
company filter is added by the session (tenancy.py), so other companies'
texts are never even compared.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select

from app import audit, embeddings
from app.auth import Account, Db
from app.documents import document_info
from app.models import (
    BusinessProfile,
    Company,
    Competitor,
    CompetitorSection,
    Document,
    DocumentKind,
    DocumentSection,
    DocumentStatus,
    User,
    utc_now,
)
from app.permissions import Permission, require
from app.schemas import DocumentInfo, FoundPage, FoundSection, SearchRequest
from app.tenancy import CompanySession
from app.website import site_of

# From 0 (nothing in common) to 1 (the same). Tried out with 20 questions:
# all right answers were above this, and 7 of 8 unrelated questions below.
MIN_SCORE = 0.45

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/knowledge", tags=["knowledge"])
Viewer = Annotated[Account, Depends(require(Permission.VIEW_COMPANY))]
Editor = Annotated[Account, Depends(require(Permission.EDIT_PROFILE))]


NOT_READY = HTTPException(
    status.HTTP_503_SERVICE_UNAVAILABLE,
    "The search is not ready yet. It needs the internet once, to download its model.",
)


def _best(rows, question: str, limit: int) -> dict[int, float]:
    """The IDs of the rows that fit best, with their scores. Best first."""
    import numpy

    if not rows:
        return {}
    vectors = numpy.frombuffer(b"".join(row.embedding for row in rows), "<f4")
    vectors = vectors.reshape(len(rows), -1)
    scores = vectors @ numpy.frombuffer(embeddings.embed_question(question), "<f4")
    return {
        rows[index].id: float(scores[index])
        for index in numpy.argsort(-scores, kind="stable")[:limit]
        if scores[index] >= MIN_SCORE
    }


def search(db: CompanySession, question: str, limit: int) -> list[FoundSection]:
    """The best sections first, with their source. Empty when nothing fits."""
    rows = db.execute(
        select(DocumentSection.id, DocumentSection.embedding)
        # While a website is read again, its old text can still be found.
        .where(DocumentSection.is_used, DocumentSection.embedding.is_not(None))
        .order_by(DocumentSection.id)
    ).all()
    best = _best(rows, question, limit)
    found = db.execute(
        select(
            DocumentSection.id,
            DocumentSection.document_id,
            DocumentSection.location,
            DocumentSection.text,
            Document.name.label("document_name"),
        )
        .join(Document, Document.id == DocumentSection.document_id)
        .where(DocumentSection.id.in_(best))
    ).mappings()
    results = [FoundSection(**row, score=round(best[row["id"]], 3)) for row in found]
    return sorted(results, key=lambda section: -section.score)


def search_competitors(db: CompanySession, question: str, limit: int) -> list[FoundPage]:
    """The same for the websites of confirmed competitors. Kept apart from
    search(), because it is not what the company says about itself.
    """
    rows = db.execute(
        select(CompetitorSection.id, CompetitorSection.embedding)
        .join(Competitor, Competitor.id == CompetitorSection.competitor_id)
        .where(
            Competitor.is_confirmed,
            Competitor.is_sample.is_(False),
            CompetitorSection.embedding.is_not(None),
            CompetitorSection.location.is_not(None),
        )
        .order_by(CompetitorSection.id)
    ).all()
    best = _best(rows, question, limit)
    found = db.execute(
        select(
            CompetitorSection.id,
            CompetitorSection.competitor_id,
            Competitor.name.label("competitor"),
            CompetitorSection.location.label("url"),
            CompetitorSection.text,
        )
        .join(Competitor, Competitor.id == CompetitorSection.competitor_id)
        .where(CompetitorSection.id.in_(best))
    ).mappings()
    results = [FoundPage(**row, score=round(best[row["id"]], 3)) for row in found]
    return sorted(results, key=lambda page: -page.score)


@router.post("/search", response_model=list[FoundSection])
def search_documents(data: SearchRequest, account: Viewer, db: Db):
    # POST, because the address of a request ends up in the server's log and
    # a question can be private.
    try:
        return search(db, data.question, data.limit)
    except embeddings.ModelUnavailable as error:
        logger.warning("Search model unavailable: %s", error)
        raise NOT_READY from None


@router.post(
    "/website", status_code=status.HTTP_202_ACCEPTED, response_model=DocumentInfo
)
def read_website(account: Editor, request: Request, db: Db):
    """Asks the worker to read the website of the business profile, or to read it
    again. A company has only one website.
    """
    # The company is locked, so that two requests cannot add it twice.
    db.commit()
    db.execute(
        select(Company.id).where(Company.id == account.company.id).with_for_update()
    )
    url = db.scalar(select(BusinessProfile.website))
    if not url:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Enter your website in the business profile first.",
        )
    document = db.scalar(
        select(Document)
        .where(Document.kind == DocumentKind.WEBSITE)
        .with_for_update()
    )
    if document is None:
        document = Document(kind=DocumentKind.WEBSITE, size=0)
        db.add(document)
    elif document.url == url and document.status in (
        DocumentStatus.WAITING,
        DocumentStatus.READING,
    ):
        return document_info(document, db.get(User, document.uploaded_by_id))
    elif document.status is DocumentStatus.READING:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Your old website is being read right now. Please try again in a few"
            " minutes.",
        )
    elif site_of(document.url) != site_of(url):
        # What another website said must not stay, even if the new one fails.
        db.execute(
            delete(DocumentSection).where(DocumentSection.document_id == document.id)
        )
    document.name = site_of(url)
    document.url = url
    document.status = DocumentStatus.WAITING
    document.error = None
    document.uploaded_by_id = account.user.id
    document.created_at = utc_now()
    audit.record(
        db,
        "website_read_requested",
        request,
        user_id=account.user.id,
        details={"name": document.name},
    )
    db.commit()
    return document_info(document, account.user)
