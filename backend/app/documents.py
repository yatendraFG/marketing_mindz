"""The company's documents: upload, list, download and remove.

Its website is in the same list, but has no file. knowledge.py adds it.

The company filter on every query below is added by the session (tenancy.py),
so another company's documents are simply "not found".
"""

import unicodedata
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from app import audit, storage
from app.auth import Account, Db
from app.models import Company, Document, DocumentKind, DocumentSection, User
from app.permissions import Permission, require
from app.schemas import DocumentInfo, SectionChange, SectionInfo
from app.tenancy import CompanySession

router = APIRouter(prefix="/documents", tags=["documents"])
Viewer = Annotated[Account, Depends(require(Permission.VIEW_COMPANY))]
Editor = Annotated[Account, Depends(require(Permission.EDIT_PROFILE))]

NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")


def _refuse(message: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, message)


def _clean_name(name: str) -> str:
    """Keeps only the file name, without folders or invisible characters."""
    name = unicodedata.normalize("NFC", name).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C").strip()
    if len(name) > 255:
        raise _refuse("The file name is too long.")
    return name


def _kind_of(name: str) -> DocumentKind:
    files = [kind for kind in DocumentKind if kind is not DocumentKind.WEBSITE]
    ending = Path(name).suffix[1:].lower()
    if ending not in files:
        kinds = ", ".join(kind.upper() for kind in files)
        raise _refuse(f"This type of file cannot be used. Use {kinds}.")
    return DocumentKind(ending)


def _find(db: CompanySession, document_id: int) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise NOT_FOUND
    return document


@router.get("", response_model=list[DocumentInfo])
def list_documents(account: Viewer, db: Db):
    """Newest first."""
    return db.execute(
        select(
            *(Document.__table__.c[name] for name in DocumentInfo.COLUMNS),
            User.full_name.label("uploaded_by"),
        )
        .select_from(Document)
        .join(User, User.id == Document.uploaded_by_id)
        .order_by(Document.id.desc())
    ).all()


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DocumentInfo)
async def upload(
    name: Annotated[str, Query(max_length=1000)],
    account: Editor,
    request: Request,
    db: Db,
):
    """Takes the file itself as the body of the request.

    It is read piece by piece, only after the login and role were checked, and
    stops at the limit. So nobody can fill up the disk.
    """
    name = _clean_name(name)
    kind = _kind_of(name)
    key = storage.new_key()
    path = storage.path_of(account.company.id, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = False
    try:
        size = 0
        with path.open("xb") as file:
            async for piece in request.stream():
                size += len(piece)
                if size > storage.MAX_FILE_BYTES:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        "This file is too large. The limit is 20 MB.",
                    )
                file.write(piece)
        await run_in_threadpool(storage.check_content, path, kind)
        document = Document(
            name=name,
            kind=kind,
            size=size,
            storage_key=key,
            uploaded_by_id=account.user.id,
        )
        await run_in_threadpool(_save, db, document, account, request)
        saved = True
    except storage.UnusableFile as error:
        raise _refuse(str(error)) from None
    finally:
        if not saved:
            path.unlink(missing_ok=True)
    return document_info(document, account.user)


def document_info(document: Document, uploaded_by: User) -> DocumentInfo:
    values = {name: getattr(document, name) for name in DocumentInfo.COLUMNS}
    return DocumentInfo(**values, uploaded_by=uploaded_by.full_name)


def _save(
    db: CompanySession, document: Document, account: Account, request: Request
) -> None:
    # The company is locked, so that several uploads at the same moment cannot
    # pass the limit together. The commit makes the sum below see them all.
    db.commit()
    db.execute(
        select(Company.id).where(Company.id == account.company.id).with_for_update()
    )
    used = db.scalar(select(func.coalesce(func.sum(Document.size), 0)))
    if used + document.size > storage.MAX_COMPANY_BYTES:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Your company's 200 MB are full. Remove a document first.",
        )
    db.add(document)
    audit.record(
        db,
        "document_uploaded",
        request,
        user_id=account.user.id,
        details={"name": document.name},
    )
    db.commit()


@router.get("/{document_id}/file", response_class=FileResponse)
def download(document_id: int, account: Viewer, db: Db) -> FileResponse:
    document = _find(db, document_id)
    if document.storage_key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "A website has no file.")
    path = storage.path_of(document.company_id, document.storage_key)
    if not path.is_file():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "The file is missing on the server PC."
        )
    # Always saved as a file and never opened as a page of our own website,
    # because it could contain scripts.
    return FileResponse(
        path,
        filename=document.name,
        media_type="application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )


@router.get("/{document_id}/sections", response_model=list[SectionInfo])
def list_sections(
    document_id: int,
    account: Viewer,
    db: Db,
    after: int = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    """The text that was found, in order. For more, pass the last position."""
    _find(db, document_id)
    return db.scalars(
        select(DocumentSection)
        .where(
            DocumentSection.document_id == document_id,
            DocumentSection.position > after,
        )
        .order_by(DocumentSection.position)
        .limit(limit)
    ).all()


@router.patch("/{document_id}/sections/{section_id}", response_model=SectionInfo)
def switch_section(
    document_id: int,
    section_id: int,
    data: SectionChange,
    account: Editor,
    request: Request,
    db: Db,
):
    """Switches off a section that is wrong, so that the search ignores it."""
    document = _find(db, document_id)
    section = db.get(DocumentSection, section_id)
    if section is None or section.document_id != document_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Section not found.")
    if section.is_used != data.is_used:
        section.is_used = data.is_used
        audit.record(
            db,
            "section_switched_on" if data.is_used else "section_switched_off",
            request,
            user_id=account.user.id,
            details={"name": document.name, "section": section.position},
        )
        db.commit()
    return section


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(document_id: int, account: Editor, request: Request, db: Db) -> None:
    """Removes the file, its text and its search data for good."""
    document = _find(db, document_id)
    db.delete(document)
    audit.record(
        db,
        "document_removed",
        request,
        user_id=account.user.id,
        details={"name": document.name},
    )
    db.flush()
    try:
        if document.storage_key is not None:
            storage.path_of(document.company_id, document.storage_key).unlink(
                missing_ok=True
            )
    except PermissionError:  # Windows: the file is open somewhere
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This file is being read right now. Please try again in a moment.",
        ) from None
    db.commit()
