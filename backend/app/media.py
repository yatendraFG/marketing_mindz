"""Pictures and videos that people upload for a topic.

The company filter on every query is added by the session. contents_api.py
chooses which platforms use a file.
"""

import contextlib
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from app import audit, storage, uploads
from app.auth import Account, Db
from app.models import (
    Company,
    Content,
    ContentMedia,
    Media,
    MediaKind,
    Topic,
    User,
    utc_now,
)
from app.permissions import Permission, require
from app.schemas import MediaInfo
from app.tenancy import CompanySession

router = APIRouter(tags=["media"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))
Editor = Annotated[Account, Depends(require(Permission.EDIT_CONTENT))]

# Files for a post that was never made are removed after this time.
LOOSE_FILES = timedelta(days=1)
TYPES = {
    MediaKind.JPG: "image/jpeg",
    MediaKind.PNG: "image/png",
    MediaKind.MP4: "video/mp4",
}


def _kind_of(name: str) -> MediaKind:
    ending = Path(name).suffix[1:].lower().replace("jpeg", "jpg")
    if ending not in set(MediaKind):
        raise uploads.refuse("This type of file cannot be used. Use JPG, PNG or MP4.")
    return MediaKind(ending)


def _find(db: CompanySession, model, row_id: int, name: str):
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{name} not found.")
    return row


def _info(media: Media, uploaded_by: User) -> MediaInfo:
    values = {name: getattr(media, name) for name in MediaInfo.COLUMNS}
    return MediaInfo(**values, uploaded_by=uploaded_by.full_name)


@router.get(
    "/topics/{topic_id}/media", response_model=list[MediaInfo], dependencies=[CanView]
)
def list_media(topic_id: int, db: Db):
    """Oldest first."""
    _find(db, Topic, topic_id, "Topic")
    rows = db.execute(
        select(Media, User)
        .join(User, User.id == Media.uploaded_by_id)
        .where(Media.topic_id == topic_id)
        .order_by(Media.id)
    )
    return [_info(media, user) for media, user in rows]


@router.post(
    "/topics/{topic_id}/media",
    status_code=status.HTTP_201_CREATED,
    response_model=MediaInfo,
)
async def upload(
    topic_id: int,
    name: Annotated[str, Query(max_length=1000)],
    account: Editor,
    request: Request,
    db: Db,
):
    """The file itself is the body of the request, as in documents.py."""
    await run_in_threadpool(_find, db, Topic, topic_id, "Topic")
    return await _receive(topic_id, name, account, request, db)


@router.post("/media", status_code=status.HTTP_201_CREATED, response_model=MediaInfo)
async def upload_first(
    name: Annotated[str, Query(max_length=1000)],
    account: Editor,
    request: Request,
    db: Db,
):
    """For "Create post", where the post itself comes later."""
    return await _receive(None, name, account, request, db)


async def _receive(
    topic_id: int | None, name: str, account: Account, request: Request, db
) -> MediaInfo:
    name = uploads.clean_name(name)
    kind = _kind_of(name)
    media = Media(
        topic_id=topic_id, name=name, kind=kind, uploaded_by_id=account.user.id
    )

    def save(key: str, size: int) -> None:
        media.storage_key, media.size = key, size
        _save(db, media, account, request)

    video = kind is MediaKind.MP4
    await uploads.receive(
        request,
        account.company.id,
        storage.MAX_VIDEO_BYTES if video else storage.MAX_PICTURE_BYTES,
        lambda path: storage.check_media(path, kind),
        save,
    )
    return _info(media, account.user)


def _save(db: CompanySession, media: Media, account: Account, request: Request) -> None:
    # The company is locked, as for documents, so that several uploads at the
    # same moment cannot pass the limit together.
    db.commit()
    db.execute(
        select(Company.id).where(Company.id == account.company.id).with_for_update()
    )
    forgotten = db.scalars(
        select(Media)
        .where(Media.topic_id.is_(None), Media.created_at < utc_now() - LOOSE_FILES)
        .with_for_update()
    ).all()
    for old in forgotten:
        db.delete(old)
    db.flush()
    used = db.scalar(select(func.coalesce(func.sum(Media.size), 0)))
    if used + media.size > storage.MAX_COMPANY_MEDIA_BYTES:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Your company's 1 GB for pictures and videos is full. Remove a file first.",
        )
    db.add(media)
    _record(db, "media_uploaded", request, account, media)
    keys = [old.storage_key for old in forgotten]
    db.commit()
    for key in keys:
        with contextlib.suppress(HTTPException):  # open somewhere: it only takes space
            uploads.remove_file(account.company.id, key)


def _record(db, action: str, request: Request, account: Account, media: Media) -> None:
    details = {"name": media.name}
    audit.record(db, action, request, user_id=account.user.id, details=details)


@router.get(
    "/media/{media_id}/file", response_class=FileResponse, dependencies=[CanView]
)
def show(media_id: int, db: Db) -> FileResponse:
    """Can be shown inside a page: the content was checked when it was uploaded."""
    media = _find(db, Media, media_id, "File")
    path = storage.path_of(media.company_id, media.storage_key)
    if not path.is_file():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "The file is missing on the server PC."
        )
    return FileResponse(
        path,
        filename=media.name,
        media_type=TYPES[media.kind],
        content_disposition_type="inline",
        headers={
            # Never treated as a page, whatever is hidden inside the file.
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/media/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(media_id: int, account: Editor, request: Request, db: Db) -> None:
    """Only when no platform uses it, so that no content changes unnoticed."""
    db.commit()
    # Locked, so that nobody chooses it in the meantime: see choose_media().
    media = db.scalar(select(Media).where(Media.id == media_id).with_for_update())
    if media is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    used = db.scalar(
        select(func.count(Content.id))
        .join(ContentMedia, ContentMedia.content_id == Content.id)
        .where(ContentMedia.media_id == media_id)
    )
    if used:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This file is used by the content of a platform. Take it out there first.",
        )
    db.delete(media)
    _record(db, "media_removed", request, account, media)
    db.flush()
    uploads.remove_file(media.company_id, media.storage_key)
    db.commit()
