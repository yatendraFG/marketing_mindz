"""Ideas for topics: the company's own knowledge, the pages of competitors, and what
is known about a subject that somebody types in. People collect what they like in
one list, "My topics", and make posts from it: see quick_posts.py.

Everything here is real text that the worker has read before. No AI is asked, so
it costs nothing. drafts.py makes a ready post from a topic of "My topics", and a
person reads and approves it. Of competitors, only the idea is used.
"""

import logging
import re
from itertools import zip_longest
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select

from app import embeddings
from app.auth import Account, Db
from app.drafts import QUESTIONS
from app.knowledge import NOT_READY, search, search_competitors
from app.models import (
    Audience,
    Company,
    Competitor,
    CompetitorSection,
    Document,
    DocumentSection,
    DocumentStatus,
    Product,
    SavedIdea,
    Topic,
    User,
)
from app.permissions import Permission, require
from app.schemas import (
    CompetitorPage,
    IdeaResults,
    IdeaSource,
    KnowledgeIdea,
    SavedIdeaAdd,
    SavedIdeaInfo,
    SearchRequest,
)
from app.tenancy import CompanySession
from app.website import ARTICLE

MAX_EXCERPT = 300
MAX_TITLE = 100
MAX_TEXT = 1000  # of an idea from the own knowledge
AUDIENCES_OF_ONE = 2  # how many topics for audiences each product gets
MAX_IDEAS = 40
MAX_SAVED = 200
# From one document: how many ideas, from how many sections at the beginning.
IDEAS_OF_ONE, SECTIONS_OF_ONE = 6, 60
SHORTEST_IDEA = 40  # characters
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
Editor = Annotated[Account, Depends(require(Permission.EDIT_TOPICS))]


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


def _title(text: str) -> str:
    title = " ".join(text.strip().partition("\n")[0].split()).lstrip("#*•- ")
    return title if len(title) <= MAX_TITLE else f"{title[: MAX_TITLE - 1]}…"


def _lines(text: str) -> str:
    """The text of an idea, with its lines but without empty ones."""
    lines = (" ".join(line.split()) for line in text.splitlines())
    text = "\n".join(line for line in lines if line)
    return text if len(text) <= MAX_TEXT else f"{text[: MAX_TEXT - 1]}…"


def _product_ideas(db: CompanySession) -> list[list[KnowledgeIdea]]:
    """Several topics for each product. They claim nothing that nobody wrote."""
    audiences = db.scalars(
        select(Audience.name).order_by(Audience.id).limit(AUDIENCES_OF_ONE)
    ).all()
    return [
        [
            KnowledgeIdea(
                product_id=product.id,
                title=title[:200],
                text=_lines(product.description or ""),
                source=f"Your {product.kind}s",
            )
            for title in (
                f"Meet our {product.kind}: {product.name}",
                *(f"{product.name} for {audience}" for audience in audiences),
                f"{QUESTIONS}{product.name}",
            )
        ]
        for product in db.scalars(select(Product).order_by(Product.id).limit(MAX_IDEAS))
    ]


def knowledge_ideas(db: CompanySession) -> list[KnowledgeIdea]:
    """Products and documents take turns, with one idea for each page."""
    rows = db.execute(
        select(
            DocumentSection.id,
            DocumentSection.document_id,
            DocumentSection.location,
            DocumentSection.position,
            DocumentSection.text,
            Document.name,
        )
        .join(Document, Document.id == DocumentSection.document_id)
        .where(
            DocumentSection.is_used,
            DocumentSection.position <= SECTIONS_OF_ONE,
            Document.status == DocumentStatus.READY,
        )
        .order_by(DocumentSection.document_id.desc(), DocumentSection.position)
    )
    found: dict[int, dict[str, KnowledgeIdea]] = {}
    for section_id, document_id, location, position, text, name in rows:
        title, is_page = _title(text), (location or "").startswith("http")
        if len(text) < SHORTEST_IDEA or len(title) < 3:
            continue
        if is_page and _NO_IDEA.search(urlsplit(location).path):
            continue
        of_one = found.setdefault(document_id, {})
        key = location or str(position)
        if len(of_one) < IDEAS_OF_ONE and key not in of_one:
            rest = text.strip().partition("\n")[2] or text
            of_one[key] = KnowledgeIdea(
                document_section_id=section_id,
                title=title,
                text=_lines(rest),
                source=location if is_page else ", ".join(filter(None, (name, location))),
            )
    turns = zip_longest(
        *_product_ideas(db), *(of_one.values() for of_one in found.values())
    )
    return [idea for turn in turns for idea in turn if idea][:MAX_IDEAS]


def evidence_of(db: CompanySession, data: IdeaSource) -> list[dict[str, str]]:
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
    if data.product_id:
        name = db.scalar(select(Product.name).where(Product.id == data.product_id))
        if name is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "This product does not exist any more."
            )
        return [{"kind": "profile", "label": name}]
    return []


@router.get(
    "/competitors", response_model=list[CompetitorPage], dependencies=[CanView]
)
def list_competitor_pages(db: Db):
    return competitor_pages(db)


@router.get(
    "/knowledge", response_model=list[KnowledgeIdea], dependencies=[CanView]
)
def list_knowledge_ideas(db: Db):
    return knowledge_ideas(db)


# My topics


def _saved(db: CompanySession, *conditions) -> list[SavedIdeaInfo]:
    """What was not used for a post yet, newest first."""
    rows = db.execute(
        select(SavedIdea, User.full_name)
        .join(User, User.id == SavedIdea.added_by_id)
        .where(SavedIdea.topic_id.is_(None), *conditions)
        .order_by(SavedIdea.id.desc())
    )
    names = ("id", "title", "text", "evidence", "source_key", "created_at")
    return [
        SavedIdeaInfo(**{name: getattr(idea, name) for name in names}, added_by=person)
        for idea, person in rows
    ]


@router.get("/saved", response_model=list[SavedIdeaInfo], dependencies=[CanView])
def list_saved(db: Db):
    return _saved(db)


@router.post(
    "/saved", status_code=status.HTTP_201_CREATED, response_model=SavedIdeaInfo
)
def save_idea(data: SavedIdeaAdd, account: Editor, db: Db):
    """Selecting the same one again changes nothing."""
    # Locked, so that a double click is always noticed.
    db.commit()
    db.execute(select(Company.id).where(Company.id == db.company_id).with_for_update())
    key = next((f"{name}:{value}" for name, value in data.chosen().items()), None)
    # One source can give several topics, such as a product.
    source = SavedIdea.source_key == key if key else SavedIdea.source_key.is_(None)
    if found := _saved(db, source, SavedIdea.title == data.title):
        return found[0]
    waiting = select(func.count(SavedIdea.id)).where(SavedIdea.topic_id.is_(None))
    if db.scalar(waiting) >= MAX_SAVED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"My topics is full, with {MAX_SAVED}. Use or remove some first.",
        )
    idea = SavedIdea(
        title=data.title,
        text=data.text,
        evidence=evidence_of(db, data),
        source_key=key,
        added_by_id=account.user.id,
    )
    db.add(idea)
    db.commit()
    return _saved(db, SavedIdea.id == idea.id)[0]


@router.delete("/saved/{idea_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved(idea_id: int, account: Editor, db: Db) -> None:
    db.commit()
    db.delete(lock_saved(db, idea_id))
    db.commit()


def lock_saved(db: CompanySession, idea_id: int) -> SavedIdea:
    idea = db.scalar(
        select(SavedIdea)
        .where(SavedIdea.id == idea_id, SavedIdea.topic_id.is_(None))
        .with_for_update()
    )
    if idea is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "This topic is not in “My topics” any more."
        )
    return idea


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
