"""Uploaded files on this PC, one folder per company.

Files get a random name. The name that the user sees is only in the database,
so it can never point to another place on the disk.
"""

import secrets
import zipfile
from pathlib import Path

from app.config import settings
from app.models import DocumentKind, MediaKind

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_COMPANY_BYTES = 200 * 1024 * 1024
# Pictures and videos have their own space.
MAX_PICTURE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 100 * 1024 * 1024
MAX_COMPANY_MEDIA_BYTES = 1024 * 1024 * 1024
# Office files are ZIP files. A tiny one can unpack into something enormous.
MAX_UNPACKED_BYTES = 200 * 1024 * 1024

# What [Content_Types].xml says about the main part of each kind of file.
# Files with macros have another type, and are refused.
_OFFICE_TYPES = {
    DocumentKind.DOCX: b"wordprocessingml.document.main+xml",
    DocumentKind.XLSX: b"spreadsheetml.sheet.main+xml",
    DocumentKind.PPTX: b"presentationml.presentation.main+xml",
}
_OLD_OR_LOCKED_OFFICE = b"\xd0\xcf\x11\xe0"


class UnusableFile(Exception):
    """The file cannot be accepted. The message is shown to the user."""


def new_key() -> str:
    return secrets.token_hex(16)


def path_of(company_id: int, key: str) -> Path:
    return settings.storage_dir / str(company_id) / key


def check_content(path: Path, kind: DocumentKind) -> None:
    """Checks that the file really is what its name says."""
    with path.open("rb") as file:
        start = file.read(1024)
    if not start:
        raise UnusableFile("This file is empty.")
    if kind is DocumentKind.PDF:
        valid = b"%PDF-" in start
    elif kind in _OFFICE_TYPES:
        if start.startswith(_OLD_OR_LOCKED_OFFICE):
            raise UnusableFile(
                "This file has a password or an old format. Save it without a"
                f" password as .{kind} and try again."
            )
        valid = _is_office_file(path, _OFFICE_TYPES[kind])
    else:
        valid = _is_text(path, start)
    if not valid:
        raise UnusableFile(f"This is not a valid .{kind} file.")


def check_media(path: Path, kind: MediaKind) -> None:
    """Checks that a picture or video really is what its name says."""
    with path.open("rb") as file:
        start = file.read(1024)
    if not start:
        raise UnusableFile("This file is empty.")
    if kind is MediaKind.JPG:
        valid = start.startswith(b"\xff\xd8\xff")
    elif kind is MediaKind.PNG:
        valid = start.startswith(b"\x89PNG\r\n\x1a\n")
    else:
        valid = _is_mp4(start)
    if not valid:
        raise UnusableFile(f"This is not a valid .{kind} file.")


def _is_mp4(start: bytes) -> bool:
    """An MP4 begins with a list of the standards that it follows. Videos of
    QuickTime and pictures of iPhones begin like it, but name other standards.
    """
    if start[4:8] != b"ftyp":
        return False
    listed = start[8 : int.from_bytes(start[:4], "big")]
    names = [listed[:4], *(listed[n : n + 4] for n in range(8, len(listed), 4))]
    return any(name.startswith((b"mp4", b"iso", b"avc1", b"M4V")) for name in names)


def _is_office_file(path: Path, content_type: bytes) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise UnusableFile("This file is too large when unpacked.")
            with archive.open("[Content_Types].xml") as types:
                return content_type in types.read(1024 * 1024)
    except (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError, OSError):
        return False


def _is_text(path: Path, start: bytes) -> bool:
    if start.startswith((b"\xff\xfe", b"\xfe\xff")):  # UTF-16, used by Windows
        return True
    # Text never contains zero bytes. Pictures and programs nearly always do.
    return b"\0" not in path.read_bytes()
