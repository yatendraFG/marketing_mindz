"""The rules for making content: one text for each topic and platform.

    waiting -> writing -> draft (or failed) -> waiting, to write it again

- Content is only written for approved topics.
- When a topic changes later, its content stays, and shows that it is older.
- Before the AI writes a text again, the old one is saved with the comment.
- A platform can be taken away again, except while the AI is writing.
- Nothing here approves anything. Approving content follows in Stage 8.
"""

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, select

from app import audit
from app.models import (
    Content,
    ContentMedia,
    ContentRewrite,
    ContentStatus,
    ContentText,
    Media,
    Platform,
    Topic,
    utc_now,
)
from app.profile import CHANGED_BY_SOMEONE_ELSE
from app.tenancy import CompanySession
from app.topics import approved_topics

S = ContentStatus
TEXT_FIELDS = tuple(ContentText.__annotations__)


def _approved_topic(db: CompanySession, topic_id: int) -> Topic:
    """The topic, locked, so that nobody edits it until we are finished."""
    topic = db.scalar(
        approved_topics()
        .where(Topic.id == topic_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if topic is not None:
        return topic
    if db.get(Topic, topic_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        "Approve the topic first. Content is only made for approved topics.",
    )


def _lock(db: CompanySession, content_id: int, version: int) -> Content:
    content = db.scalar(
        select(Content)
        .where(Content.id == content_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if content is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    if content.version != version:
        raise CHANGED_BY_SOMEONE_ELSE
    if content.status not in (S.DRAFT, S.FAILED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This is not possible, because the AI is still writing this content.",
        )
    return content


def _record(db, request, action: str, user_id: int, topic: Topic, platforms) -> None:
    audit.record(
        db,
        action,
        request,
        user_id=user_id,
        details={"name": topic.title, "platforms": [str(name) for name in platforms]},
    )


def choose_platforms(
    db: CompanySession,
    request: Request,
    topic_id: int,
    topic_version: int,
    platforms: set[Platform],
    user_id: int,
) -> list[Content]:
    """Asks the AI for content for each platform that has none yet."""
    db.commit()
    topic = _approved_topic(db, topic_id)
    if topic.version != topic_version:
        raise CHANGED_BY_SOMEONE_ELSE
    existing = db.scalars(select(Content.platform).where(Content.topic_id == topic_id))
    missing = set(platforms) - set(existing)
    new = [
        Content(
            topic_id=topic_id,
            topic_version=topic.version,
            platform=platform,
            requested_by_id=user_id,
        )
        for platform in Platform  # always in the same order
        if platform in missing
    ]
    if new:
        db.add_all(new)
        names = [content.platform for content in new]
        _record(db, request, "content_requested", user_id, topic, names)
    db.commit()
    return new


def open_for_editing(db: CompanySession, content_id: int, version: int) -> Content:
    """The content as a draft. The caller changes and commits it.

    After a failure a person can also write the text without the AI.
    """
    db.commit()
    content = _lock(db, content_id, version)
    if content.status is S.FAILED:
        content.is_sample = False
    content.status = S.DRAFT
    content.error = None
    content.changed_at = utc_now()
    return content


def choose_media(
    db: CompanySession, content_id: int, version: int, media_ids: set[int]
) -> Content | None:
    """Uses exactly these files of the topic. The caller commits it.

    Nothing comes back when they were chosen already.
    """
    db.commit()
    # Locked before the content, so that nobody removes a file in the meantime.
    topics = db.scalars(
        select(Media.topic_id).where(Media.id.in_(media_ids)).with_for_update()
    ).all()
    content = _lock(db, content_id, version)
    if topics != [content.topic_id] * len(media_ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    chosen = ContentMedia.content_id == content_id
    if set(db.scalars(select(ContentMedia.media_id).where(chosen))) == media_ids:
        return None
    db.execute(delete(ContentMedia).where(chosen))
    db.add_all(
        ContentMedia(content_id=content_id, media_id=media_id)
        for media_id in sorted(media_ids)
    )
    content.changed_at = utc_now()  # another version, as for a new text
    return content


def remove_platform(
    db: CompanySession, request: Request, content_id: int, version: int, user_id: int
) -> None:
    """Removes the content with its history. The files of the topic stay."""
    db.commit()
    content = _lock(db, content_id, version)
    topic = db.get(Topic, content.topic_id)
    _record(db, request, "content_removed", user_id, topic, [content.platform])
    db.delete(content)
    db.commit()


def ask_ai_to_write_again(
    db: CompanySession,
    request: Request,
    content_id: int,
    version: int,
    comment: str | None,
    user_id: int,
) -> Content:
    """Gives the content of one platform back to the worker.

    The old text stays in place until the worker has a new one.
    """
    comment = (comment or "").strip()
    db.commit()
    found = db.get(Content, content_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    # Always the topic first, as in choose_platforms, so nobody waits in a circle.
    topic = _approved_topic(db, found.topic_id)
    content = _lock(db, content_id, version)
    if content.status is S.DRAFT:
        if not comment:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Please write what should change.",
            )
        db.add(
            ContentRewrite(
                content_id=content.id,
                content_version=content.version,
                comment=comment,
                is_sample=content.is_sample,
                user_id=user_id,
                **{name: getattr(content, name) for name in TEXT_FIELDS},
            )
        )
    content.status = S.WAITING
    content.error = None
    # The comment itself stays out of the audit log.
    names = [content.platform]
    _record(db, request, "content_rewrite_requested", user_id, topic, names)
    db.commit()
    return content
