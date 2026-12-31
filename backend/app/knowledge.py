"""Finds the parts of a company's documents that fit a question.

Later, the AI gets its facts about a company from search() as well. The
company filter is added by the session (tenancy.py), so other companies'
texts are never even compared.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app import embeddings
from app.auth import Account, Db
from app.models import Document, DocumentSection, DocumentStatus
from app.permissions import Permission, require
from app.schemas import FoundSection, SearchRequest
from app.tenancy import CompanySession

# From 0 (nothing in common) to 1 (the same). Tried out with 20 questions:
# all right answers were above this, and 7 of 8 unrelated questions below.
MIN_SCORE = 0.45

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/knowledge", tags=["knowledge"])
Viewer = Annotated[Account, Depends(require(Permission.VIEW_COMPANY))]


def search(db: CompanySession, question: str, limit: int) -> list[FoundSection]:
    """The best sections first, with their source. Empty when nothing fits."""
    import numpy

    rows = db.execute(
        select(DocumentSection.id, DocumentSection.embedding)
        .join(Document, Document.id == DocumentSection.document_id)
        .where(
            Document.status == DocumentStatus.READY,
            DocumentSection.is_used,
            DocumentSection.embedding.is_not(None),
        )
        .order_by(DocumentSection.id)
    ).all()
    if not rows:
        return []
    vectors = numpy.frombuffer(b"".join(row.embedding for row in rows), "<f4")
    vectors = vectors.reshape(len(rows), -1)
    scores = vectors @ numpy.frombuffer(embeddings.embed_question(question), "<f4")
    best = {
        rows[index].id: float(scores[index])
        for index in numpy.argsort(-scores, kind="stable")[:limit]
        if scores[index] >= MIN_SCORE
    }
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


@router.post("/search", response_model=list[FoundSection])
def search_documents(data: SearchRequest, account: Viewer, db: Db):
    # POST, because the address of a request ends up in the server's log and
    # a question can be private.
    try:
        return search(db, data.question, data.limit)
    except embeddings.ModelUnavailable as error:
        logger.warning("Search model unavailable: %s", error)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The search is not ready yet. It needs the internet once, to download"
            " its model.",
        ) from None
