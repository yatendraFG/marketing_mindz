"""Ideas for topics: the pages of competitors, and what is known about a subject
that somebody types in.

Everything here is real text that the worker has read before. No AI is asked, so
it costs nothing. Only the idea is used: a person writes the topic in their own
words, and it needs approval like all others.
"""

import logging
import re
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app import embeddings
from app.auth import Db
from app.knowledge import NOT_READY, search, search_competitors
from app.models import Competitor, CompetitorSection, Document, DocumentSection, Topic
from app.permissions import Permission, require
from app.schemas import CompetitorPage, IdeaResults, SearchRequest, TopicAdd
from app.tenancy import CompanySession
from app.website import ARTICLE

MAX_EXCERPT = 300
# Pages that say nothing about what a competitor posts or sells.
_NO_IDEA = re.compile(
    r"/(contact|privacy|terms|cookie|cart|checkout|login|sign-?in|sign-?up|register"
    r"|(my-)?account|imprint|legal|sitemap|refund|returns?|shipping)[^/]*/?$",
    re.IGNORECASE,
)
_BEFORE_NAME = re.compile(r"\s+[|–—·•-]\s+")  # as in "Diwali gifts | Delta"

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ideas", tags=["ideas"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))


def _real_competitor_pages():
    """The query for what was read on the websites of confirmed competitors."""
    return (
        select(
            CompetitorSection.competitor_id,
            Competitor.name,
            CompetitorSection.location,
            CompetitorSection.text,
        )
        .join(Competitor, Competitor.id == CompetitorSection.competitor_id)
        .where(
            Competitor.is_confirmed,
            Competitor.is_sample.is_(False),
            CompetitorSection.location.is_not(None),
        )
        .order_by(CompetitorSection.competitor_id, CompetitorSection.position)
    )


def _without_name(titles: dict[str, str]) -> dict[str, str]:
    """Leaves out the end that several pages share: the name of the website."""
    parts = {url: _BEFORE_NAME.split(title) for url, title in titles.items()}
    ends = [words[-1] for words in parts.values() if len(words) > 1]
    return {
        url: title[: title.rfind(words[-1])].rstrip(" |–—·•-")
        if len(words) > 1 and ends.count(words[-1]) > 1
        else title
        for url, title in titles.items()
        for words in [parts[url]]
    }


def competitor_pages(db: CompanySession) -> list[CompetitorPage]:
    """Each page once. Articles come first, because they are the best ideas."""
    used = {}  # address -> the newest topic that was made from it
    for topic_id, evidence in db.execute(
        select(Topic.id, Topic.evidence).order_by(Topic.id)
    ):
        used |= {item["url"]: topic_id for item in evidence if "url" in item}
    found: dict[int, dict[str, tuple[str, str]]] = {}
    names = {}
    for competitor_id, name, url, text in db.execute(_real_competitor_pages()):
        path = urlsplit(url).path
        if path.strip("/") and not _NO_IDEA.search(path):
            names[competitor_id] = name
            # The first line of the first section is the title of the page.
            title, _, rest = text.partition("\n")
            found.setdefault(competitor_id, {}).setdefault(url, (title[:200], rest))
    pages = []
    for competitor_id, texts in found.items():
        titles = _without_name({url: title for url, (title, _) in texts.items()})
        pages += [
            CompetitorPage(
                competitor_id=competitor_id,
                competitor=names[competitor_id],
                title=titles[url],
                url=url,
                text=_short(rest),
                topic_id=used.get(url),
            )
            for url, (_, rest) in texts.items()
        ]
    return sorted(pages, key=lambda page: not ARTICLE.search(urlsplit(page.url).path))


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_EXCERPT else f"{text[: MAX_EXCERPT - 1]}…"


def evidence_of(db: CompanySession, data: TopicAdd) -> list[dict[str, str]]:
    """Where the idea came from. It is looked up, and never taken from the request."""
    if data.competitor_url:
        name = db.execute(
            _real_competitor_pages().where(
                CompetitorSection.location == data.competitor_url
            )
        ).first()
        if name is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "This page of a competitor is not known any more. Choose another one.",
            )
        return [
            {"kind": "competitor", "label": name.name, "url": data.competitor_url}
        ]
    if data.document_section_id:
        name = db.scalar(
            select(Document.name)
            .join(DocumentSection, DocumentSection.document_id == Document.id)
            .where(DocumentSection.id == data.document_section_id)
        )
        if name is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "This part of your documents does not exist any more. Search again.",
            )
        return [{"kind": "document", "label": name}]
    return []


@router.get(
    "/competitors", response_model=list[CompetitorPage], dependencies=[CanView]
)
def list_competitor_pages(db: Db):
    return competitor_pages(db)


@router.post("/search", response_model=IdeaResults, dependencies=[CanView])
def search_ideas(data: SearchRequest, db: Db):
    """What the company's documents and the competitors say about a subject."""
    try:
        own = search(db, data.question, data.limit)
        sections = search_competitors(db, data.question, data.limit)
    except embeddings.ModelUnavailable as error:
        logger.warning("Search model unavailable: %s", error)
        raise NOT_READY from None
    return IdeaResults(own=own, competitors=sections)
