"""Receiving a file from the browser, for documents.py and media.py."""

import unicodedata
from collections.abc import Callable
from pathlib import Path

from fastapi import HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool

from app import storage


def refuse(message: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, message)


def clean_name(name: str) -> str:
    """Keeps only the file name, without folders or invisible characters."""
    name = unicodedata.normalize("NFC", name).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C").strip()
    if len(name) > 255:
        raise refuse("The file name is too long.")
    return name


async def receive(
    request: Request,
    company_id: int,
    max_bytes: int,
    check: Callable[[Path], None],
    save: Callable[[str, int], None],
) -> None:
    """Takes the file itself as the body of the request.

    It is read piece by piece, and stops at the limit. So nobody can fill up the
    disk. Then save(key, size) puts it in the database. After any problem, the
    file is removed again.
    """
    key = storage.new_key()
    path = storage.path_of(company_id, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = False
    try:
        size = 0
        with path.open("xb") as file:
            async for piece in request.stream():
                size += len(piece)
                if size > max_bytes:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        "This file is too large. The limit is"
                        f" {max_bytes // 1024 // 1024} MB.",
                    )
                file.write(piece)
        await run_in_threadpool(check, path)
        await run_in_threadpool(save, key, size)
        saved = True
    except storage.UnusableFile as error:
        raise refuse(str(error)) from None
    finally:
        if not saved:
            path.unlink(missing_ok=True)


def remove_file(company_id: int, key: str) -> None:
    try:
        storage.path_of(company_id, key).unlink(missing_ok=True)
    except PermissionError:  # Windows: the file is open somewhere
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This file is being read right now. Please try again in a moment.",
        ) from None
