"""Chooses platforms for a topic, and shows, changes and approves the content.

The worker writes it: see content_flow.py. What may follow what is decided in
contents.py. The company filter on every query is added by the session.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import Select, select

from app import audit, claims
from app.auth import Account, Db
from app.contents import (
    TEXT_FIELDS,
    WITH_TEXT,
    ask_ai_to_write_again,
    choose_media,
    choose_platforms,
    decide,
    open_for_editing,
    remove_platform,
    submit,
)
from app.models import (
    BrandGuidelines,
    Content,
    ContentMedia,
    ContentReview,
    ContentRewrite,
    ContentStatus,
    Media,
    Platform,
    ReviewAction,
    Topic,
    User,
)
from app.permissions import Permission, require
from app.platforms import (
    RULES,
    banned_words_in,
    media_problems,
    posted_text,
    text_problems,
)
from app.posts_api import active_posts
from app.schemas import (
    ContentDecision,
    ContentDetails,
    ContentInfo,
    ContentMediaChoice,
    ContentRewriteInfo,
    ContentRewriteRequest,
    ContentUpdate,
    ContentVersion,
    PlatformChoice,
    PlatformInfo,
    PostInfo,
    ReviewInfo,
)
from app.tenancy import CompanySession
from app.topics_api import check_period

router = APIRouter(tags=["contents"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))
Editor = Annotated[Account, Depends(require(Permission.EDIT_CONTENT))]
Reviewer = Annotated[Account, Depends(require(Permission.REVIEW_CONTENT))]


def _infos(db: CompanySession, query: Select) -> list[ContentInfo]:
    """query selects Content and Topic."""
    rows = db.execute(query).all()
    brand = db.scalar(select(BrandGuidelines))
    banned = brand.banned_words if brand else []
    files: dict[int, list[Media]] = {}
    ids = [content.id for content, _ in rows]
    for content_id, media in db.execute(
        select(ContentMedia.content_id, Media)
        .join(Media, Media.id == ContentMedia.media_id)
        .where(ContentMedia.content_id.in_(ids))
        .order_by(Media.id)
    ):
        files.setdefault(content_id, []).append(media)
    decisions: dict[int, ContentReview] = {}  # only the last one is kept
    for review in db.scalars(
        select(ContentReview)
        .where(
            ContentReview.content_id.in_(ids),
            ContentReview.action != ReviewAction.SUBMITTED,
        )
        .order_by(ContentReview.id)
    ):
        decisions[review.content_id] = review
    posts = active_posts(db, ids)
    return [
        _info(
            content,
            topic,
            files.get(content.id, []),
            banned,
            decisions.get(content.id),
            posts.get(content.id),
        )
        for content, topic in rows
    ]


def _info(
    content: Content,
    topic: Topic,
    files: list[Media],
    banned: list[str],
    decision: ContentReview | None,
    post: PostInfo | None,
) -> ContentInfo:
    platform = content.platform
    has_text = content.status in WITH_TEXT
    problems = []
    if has_text:
        problems = text_problems(platform, content) + media_problems(platform, files)
    warnings = banned_words_in(platform, content, banned) if has_text else []
    texts = {name: getattr(content, name) for name in ContentInfo.COLUMNS}
    if claims.is_note(content.error):  # not a failure, but something to check
        warnings.append(content.error)
        texts["error"] = None
    asked = content.status is ContentStatus.REVISION_REQUESTED and decision
    return ContentInfo(
        **texts,
        topic_title=topic.title,
        planned_on=topic.planned_on,
        topic_version=topic.version,
        from_older_topic=content.topic_version != topic.version,
        is_decided=decision is not None,
        requested_changes=decision.comment if asked else None,
        post=post,
        length=RULES[platform].count(posted_text(platform, content)),
        media_ids=[media.id for media in files],
        problems=problems,
        warnings=warnings,
    )


CONTENT_AND_TOPIC = select(Content, Topic).join(Topic, Topic.id == Content.topic_id)


def _of_topic(db: CompanySession, topic_id: int) -> list[ContentInfo]:
    if db.get(Topic, topic_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    found = _infos(db, CONTENT_AND_TOPIC.where(Content.topic_id == topic_id))
    order = list(Platform)
    return sorted(found, key=lambda content: order.index(content.platform))


def _details(db: CompanySession, content_id: int) -> ContentDetails:
    found = _infos(db, CONTENT_AND_TOPIC.where(Content.id == content_id))
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    rewrites = db.execute(
        select(ContentRewrite, User.full_name)
        .join(User, User.id == ContentRewrite.user_id)
        .where(ContentRewrite.content_id == content_id)
        .order_by(ContentRewrite.id)
    )
    reviews = db.execute(
        select(ContentReview, User.full_name)
        .join(User, User.id == ContentReview.user_id)
        .where(ContentReview.content_id == content_id)
        .order_by(ContentReview.id)
    )
    return ContentDetails(
        **found[0].model_dump(),
        rewrites=[
            ContentRewriteInfo(
                **{name: getattr(rewrite, name) for name in ContentRewriteInfo.COLUMNS},
                user_name=name_of_user,
            )
            for rewrite, name_of_user in rewrites
        ],
        reviews=[
            ReviewInfo(
                action=review.action,
                comment=review.comment,
                version=review.content_version,
                user_name=name_of_user,
                created_at=review.created_at,
            )
            for review, name_of_user in reviews
        ],
    )


@router.get("/platforms", response_model=list[PlatformInfo], dependencies=[CanView])
def list_platforms():
    """What each platform uses and accepts."""
    return [
        PlatformInfo(
            platform=platform,
            fields=rules.fields,
            limit=rules.limit,
            unit=rules.unit,
            title_limit=rules.title_limit,
            max_hashtags=rules.max_hashtags,
            media=sorted(rules.media),
            needs_media=rules.needs_media,
        )
        for platform, rules in RULES.items()
    ]


# The content of one topic


@router.get(
    "/topics/{topic_id}/contents",
    response_model=list[ContentInfo],
    dependencies=[CanView],
)
def contents_of_topic(topic_id: int, db: Db):
    return _of_topic(db, topic_id)


@router.post(
    "/topics/{topic_id}/contents",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=list[ContentInfo],
)
def ask_for_content(
    topic_id: int, data: PlatformChoice, account: Editor, request: Request, db: Db
):
    """Platforms that were chosen before keep their content."""
    choose_platforms(
        db, request, topic_id, data.version, set(data.platforms), account.user.id
    )
    return _of_topic(db, topic_id)


# All content


@router.get("/contents", response_model=list[ContentInfo], dependencies=[CanView])
def list_contents(db: Db, start: date, end: date):
    """For all topics from start to end, both included."""
    check_period(start, end)
    return _infos(
        db,
        CONTENT_AND_TOPIC.where(
            Topic.planned_on >= start, Topic.planned_on <= end
        ).order_by(Topic.planned_on, Topic.id, Content.id),
    )


@router.get(
    "/contents/{content_id}", response_model=ContentDetails, dependencies=[CanView]
)
def get_content(content_id: int, db: Db):
    return _details(db, content_id)


@router.put("/contents/{content_id}", response_model=ContentDetails)
def edit_content(
    content_id: int, data: ContentUpdate, account: Editor, request: Request, db: Db
):
    """Text that is over a limit is saved too, and "problems" says so."""
    before = db.get(Content, content_id)
    if before is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    values = {name: getattr(data, name) for name in TEXT_FIELDS}
    used = RULES[before.platform].fields
    if any(value for name, value in values.items() if name not in used):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "This platform does not use all of these fields.",
        )
    if (
        before.version == data.version
        and before.status in WITH_TEXT
        and all(getattr(before, name) == value for name, value in values.items())
    ):
        return _details(db, content_id)  # nothing changed
    content = open_for_editing(db, content_id, data.version)
    content.error = None  # a person has read the text and changed it
    for name, value in values.items():
        setattr(content, name, value)
    _record_edit(db, request, account, content)
    db.commit()
    return _details(db, content_id)


def _record_edit(db, request: Request, account: Account, content: Content) -> None:
    topic = db.get(Topic, content.topic_id)
    audit.record(
        db,
        "content_edited",
        request,
        user_id=account.user.id,
        details={"name": topic.title, "platforms": [content.platform.value]},
    )


@router.put("/contents/{content_id}/media", response_model=ContentDetails)
def change_media(
    content_id: int, data: ContentMediaChoice, account: Editor, request: Request, db: Db
):
    """Chooses which files of the topic this platform uses."""
    content = choose_media(db, content_id, data.version, set(data.media_ids))
    if content is not None:
        _record_edit(db, request, account, content)
        db.commit()
    return _details(db, content_id)


@router.post(
    "/contents/{content_id}/rewrite",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ContentDetails,
)
def rewrite_content(
    content_id: int,
    data: ContentRewriteRequest,
    account: Editor,
    request: Request,
    db: Db,
):
    """Lets the AI write it again. After a failure, or a request for changes, no
    comment is needed.
    """
    ask_ai_to_write_again(
        db, request, content_id, data.version, data.comment, account.user.id
    )
    return _details(db, content_id)


@router.delete("/contents/{content_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_content(
    content_id: int, version: int, account: Editor, request: Request, db: Db
) -> None:
    """Takes the platform away, with its text and history. The files stay."""
    remove_platform(db, request, content_id, version, account.user.id)


# Approving


@router.post("/contents/decision", response_model=list[ContentInfo])
def decide_contents(data: ContentDecision, account: Reviewer, request: Request, db: Db):
    """Approves content for one or several platforms, or rejects one, or asks for
    changes to one."""
    decided = decide(
        db,
        request,
        {
            content.id: (content.version, content.topic_version)
            for content in data.contents
        },
        ReviewAction(data.action),
        account.user.id,
        data.comment,
    )
    ids = [content.id for content in decided]
    return _infos(db, CONTENT_AND_TOPIC.where(Content.id.in_(ids)).order_by(Content.id))


@router.post("/contents/{content_id}/submit", response_model=ContentDetails)
def submit_content(
    content_id: int, data: ContentVersion, account: Editor, request: Request, db: Db
):
    """Sends a draft to review. Not possible as long as it has "problems"."""
    submit(db, request, content_id, data.version, account.user.id)
    return _details(db, content_id)
