"""Create post: one page on which a person writes a post and plans it at once.

There is no separate approval of a strategy, topic or content here. Pressing
"Post now" or "Schedule" is the approval, and it is saved as one. Everything else
is the same as for the monthly plan: the limits of each platform, the connected
account, and the worker that posts it. So the calendar and analytics need nothing
special. It is all or nothing: either every chosen platform gets its post, or none.
"""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app import contents, drafts, publishing, topics
from app.approved import approved_contents
from app.auth import Account, Db
from app.ideas import lock_saved
from app.models import (
    BrandGuidelines,
    Company,
    Content,
    ContentText,
    Media,
    Platform,
    Post,
    Topic,
    TopicKind,
    utc_now,
)
from app.permissions import Permission, require
from app.planning import company_zone
from app.platforms import (
    RULES,
    banned_words_in,
    media_problems,
    posted_text,
    text_problems,
)
from app.posts_api import POSTS, moment_of, post_infos
from app.schemas import (
    DraftInfo,
    DraftRequest,
    PlatformCheck,
    PostInfo,
    PostTitles,
    QuickPost,
    QuickPostDraft,
)
from app.tenancy import CompanySession

router = APIRouter(prefix="/quick-posts", tags=["create post"])
Publisher = Annotated[Account, Depends(require(Permission.PUBLISH))]

REASON = "Made with “Create post”, outside the monthly plan."
SECOND_CLICK = timedelta(minutes=10)


def _texts(data: QuickPostDraft) -> dict[Platform, dict[str, str | list | None]]:
    """What each platform gets, always in the same order."""
    with_title = "\n\n".join(filter(None, (data.title, data.text)))
    return {
        platform: {
            RULES[platform].main: data.own_texts.get(platform)
            or (data.text if RULES[platform].title_limit else with_title),
            "title": data.title if RULES[platform].title_limit else None,
            "hashtags": data.hashtags,
        }
        for platform in Platform
        if platform in data.platforms
    }


def _files(db: CompanySession, data: QuickPostDraft, topic: Topic | None = None):
    """The uploaded files. None of them may belong to another post."""
    query = select(Media).where(Media.id.in_(data.media_ids)).order_by(Media.id)
    if topic is not None:  # locked, so that nobody removes one in the meantime
        query = query.with_for_update()
    files = db.scalars(query.execution_options(populate_existing=True)).all()
    own = {None, topic and topic.id}
    if len(files) != len(set(data.media_ids)) or any(
        file.topic_id not in own for file in files
    ):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "One of the files is not there any more. Take it out, and upload it again.",
        )
    return files


@router.post("/titles", response_model=PostTitles)
def titles(data: DraftRequest, account: Publisher, db: Db):
    """Five titles for a topic, of which the person selects some. Saves nothing."""
    return drafts.titles(db, data)


@router.post("/draft", response_model=DraftInfo)
def draft(data: DraftRequest, account: Publisher, db: Db):
    """A ready post for a topic, to read and change. Saves nothing."""
    return drafts.write(db, data)


@router.post("/check", response_model=list[PlatformCheck])
def check(data: QuickPostDraft, account: Publisher, db: Db):
    """How it looks on each platform, and why it cannot be posted. Saves nothing."""
    files = _files(db, data)
    brand = db.scalar(select(BrandGuidelines))
    banned = brand.banned_words if brand else []
    answer = []
    for platform, values in _texts(data).items():
        text, rules = ContentText(), RULES[platform]
        for name in ("caption", "title", "description", "call_to_action"):
            setattr(text, name, values.get(name))
        text.hashtags = values["hashtags"]
        posted = posted_text(platform, text)
        answer.append(
            PlatformCheck(
                platform=platform,
                title=text.title,
                text=posted,
                length=rules.count(posted),
                limit=rules.limit,
                problems=text_problems(platform, text) + media_problems(platform, files),
                warnings=banned_words_in(platform, text, banned),
            )
        )
    return answer


def _refuse_second_click(db: CompanySession, texts) -> None:
    """The same text for the same platform, twice within a few minutes."""
    recent = db.scalars(
        select(Content)
        .join(Post, Post.content_id == Content.id)
        .where(
            Post.is_active,
            Content.created_at > utc_now() - SECOND_CLICK,
            Content.platform.in_(list(texts)),
        )
    )
    for content in recent:
        if all(
            getattr(content, name) == value
            for name, value in texts[content.platform].items()
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "You made exactly this post a moment ago. Look at the calendar.",
            )


def _short(line: str) -> str:
    return line if len(line) <= 80 else f"{line[:79]}…"


def _topic(db: CompanySession, data: QuickPost, day, user_id: int) -> Topic:
    """An idea of the plan that the person chose, or a new one for this post."""
    if data.topic is not None:
        return topics.approve_directly(db, data.topic.id, data.topic.version, user_id)
    idea = lock_saved(db, data.saved_idea_id) if data.saved_idea_id else None
    first_line = (data.title or data.text or "").strip().partition("\n")[0]
    topic = Topic(
        added_by_id=user_id,
        planned_on=day,
        kind=TopicKind.BUSINESS,
        title=idea.title
        if idea and not data.is_one_of_several
        else _short(first_line),
        text=data.text,
        reasoning=REASON,
        evidence=idea.evidence if idea else [],
        is_sample=False,
    )
    topics.add_approved(db, topic, user_id)
    if idea and not data.keep_idea:
        idea.topic_id = topic.id  # takes it out of "My topics"
    return topic


@router.post("", status_code=status.HTTP_201_CREATED, response_model=list[PostInfo])
def create(data: QuickPost, account: Publisher, request: Request, db: Db):
    """Without a time, the worker posts it at its next check."""
    user_id = account.user.id
    at = moment_of(db, data.at)
    time = publishing.time_of(at)
    texts = _texts(data)
    # One at a time for each company, so that a double click is always noticed.
    db.commit()
    db.execute(select(Company.id).where(Company.id == db.company_id).with_for_update())
    _refuse_second_click(db, texts)
    day = time.astimezone(company_zone(db)).date()
    topic = _topic(db, data, day, user_id)
    files = _files(db, data, topic)
    for file in files:
        file.topic_id = topic.id
    made = contents.add_approved(db, topic, texts, files, user_id)
    ids = [content.id for content in made]
    # The same rule as for everything else, also once samples do not count.
    if len(db.scalars(approved_contents().where(Content.id.in_(ids))).all()) != len(ids):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This idea is only a sample. Write the post without it.",
        )
    for content in made:
        publishing.add_post(db, request, content, at, time, user_id)
    db.commit()
    return post_infos(db, POSTS.where(Post.content_id.in_(ids)).order_by(Post.id))

