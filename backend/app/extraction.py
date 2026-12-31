"""Gets the text out of an uploaded file, in short sections with their source.

The worker runs this file as a separate program for every document:

    python -m app.extraction <path> <kind>

So a damaged file cannot stop the worker, a slow one can be ended, and all
memory is given back afterwards. It imports nothing else from the app, and
therefore knows no passwords. The answer is one JSON object.
"""

import csv
import io
import json
import logging
import re
import sys
import unicodedata
from collections.abc import Iterator
from datetime import datetime
from typing import NamedTuple

MAX_SECTION = 1000  # characters; fits in what the search model can read at once
MAX_TEXT = 2_000_000  # characters in one file, about 800 pages


class UnreadableFile(Exception):
    """The message is shown to the user."""


class Part(NamedTuple):
    """Text from one place in the file. The title is repeated in each section."""

    location: str | None
    text: str
    title: str = ""


def _clean(text: str) -> str:
    """Removes invisible characters and repeated spaces."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\v", "\n")
    text = text.encode("utf-8", "ignore").decode()  # half characters from PDFs
    text = "".join(
        c for c in text if c in "\n\t\u200c\u200d" or unicodedata.category(c)[0] != "C"
    )
    lines = (re.sub(r"[^\S\n]+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def _pieces(text: str, size: int) -> Iterator[str]:
    """Lines, or sentences and words where a line is too long."""
    for line in text.split("\n"):
        if len(line) <= size:
            yield line
            continue
        for sentence in re.split(r"(?<=[.!?।]) ", line):
            while len(sentence) > size:
                cut = sentence.rfind(" ", 1, size)
                cut = cut if cut > 0 else size
                yield sentence[:cut]
                sentence = sentence[cut:].lstrip()
            if sentence:
                yield sentence


def split(part: Part) -> Iterator[dict]:
    title = _clean(part.title)[: MAX_SECTION // 2]
    size = MAX_SECTION - len(title) - 1
    current = ""
    for piece in [*_pieces(_clean(part.text), size), None]:
        if piece is not None and len(current) + 1 + len(piece) <= size:
            current = f"{current}\n{piece}" if current else piece
            continue
        if current:
            text = f"{title}\n{current}" if title else current
            yield {"location": part.location and part.location[:500], "text": text}
        current = piece or ""


def _read_pdf(path: str) -> Iterator[Part]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted:
        raise UnreadableFile(
            "This PDF is protected with a password. Save a copy without protection"
            " and upload that."
        )
    for number, page in enumerate(reader.pages, 1):
        yield Part(f"Page {number}", page.extract_text())


def _row(cells) -> str:
    return " | ".join(text for cell in cells if (text := _cell(cell)))


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return str(value).removesuffix(" 00:00:00")
    return " ".join(str(value).split())


def _table(table) -> str:
    """A Word or PowerPoint table. Merged cells are listed once."""
    rows = []
    for row in table.rows:
        cells = []
        for cell in row.cells:
            if not any(cell._tc is seen._tc for seen in cells):
                cells.append(cell)
        rows.append(_row(cell.text for cell in cells))
    return "\n".join(rows)


def _read_docx(path: str) -> Iterator[Part]:
    """Word files have no fixed pages, so the source is the latest heading."""
    from docx import Document
    from docx.table import Table

    heading, texts = None, []
    for block in Document(path).iter_inner_content():
        if isinstance(block, Table):
            texts.append(_table(block))
        elif block.style.name.startswith(("Heading", "Title")) and block.text.strip():
            yield Part(heading, "\n".join(texts))
            heading, texts = _cell(block.text), [block.text]
        else:
            texts.append(block.text)
    yield Part(heading, "\n".join(texts))


def _shape_texts(shapes) -> Iterator[str]:
    for shape in shapes:
        if hasattr(shape, "shapes"):  # a group
            yield from _shape_texts(shape.shapes)
        elif shape.has_text_frame:
            yield shape.text_frame.text
        elif getattr(shape, "has_table", False):
            yield _table(shape.table)


def _read_pptx(path: str) -> Iterator[Part]:
    from pptx import Presentation

    for number, slide in enumerate(Presentation(path).slides, 1):
        texts = list(_shape_texts(slide.shapes))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            texts.append(slide.notes_slide.notes_text_frame.text)
        yield Part(f"Slide {number}", "\n".join(texts))


def _rows_to_part(location: str | None, rows) -> Part:
    """The first row usually names the columns, so it becomes the title."""
    texts, length = [], 0
    for row in rows:
        if text := _row(row):
            texts.append(text)
            length += len(text)
            if length > MAX_TEXT:
                break  # refused in extract()
    if len(texts) == 1:
        return Part(location, texts[0])
    return Part(location, "\n".join(texts[1:]), title=texts[0] if texts else "")


def _read_xlsx(path: str) -> Iterator[Part]:
    from openpyxl import load_workbook

    # data_only: the results of formulas instead of the formulas.
    # Opened here, because openpyxl refuses names that do not end in .xlsx.
    with open(path, "rb") as file:
        for sheet in load_workbook(file, read_only=True, data_only=True).worksheets:
            rows = sheet.iter_rows(values_only=True)
            yield _rows_to_part(f"Sheet {sheet.title}", rows)


def _decode(path: str) -> str:
    with open(path, "rb") as file:
        data = file.read()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")  # older Windows programs


def _read_txt(path: str) -> Iterator[Part]:
    yield Part(None, _decode(path))


def _read_csv(path: str) -> Iterator[Part]:
    text = _decode(path)
    try:
        dialect = csv.Sniffer().sniff(text[:10_000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    csv.field_size_limit(MAX_TEXT)
    yield _rows_to_part(None, csv.reader(io.StringIO(text, newline=""), dialect))


def _read_md(path: str) -> Iterator[Part]:
    """Like a Word file, the source is the latest heading."""
    heading, lines, in_code = None, [], False
    for line in _clean(_decode(path)).split("\n"):
        if line.startswith(("```", "~~~")):
            in_code = not in_code  # a "#" in there is not a heading
            continue
        found = None if in_code else re.match(r"#{1,6} +(.*?)[ #]*$", line)
        if found and found[1]:
            yield Part(heading, "\n".join(lines))
            heading, line, lines = found[1], found[1], []
        lines.append(line)
    yield Part(heading, "\n".join(lines))


def _json_lines(value, name: str) -> Iterator[str]:
    """One line for each group of simple values, with the names that lead to it."""
    if not isinstance(value, dict | list):
        if text := _cell(value):
            yield f"{name}: {text}" if name else text
        return
    items = value.items() if isinstance(value, dict) else ((None, v) for v in value)
    simple, nested = [], []
    for key, item in items:
        (nested if isinstance(item, dict | list) else simple).append((key, item))
    if texts := [
        f"{key}: {text}" if key else text for key, v in simple if (text := _cell(v))
    ]:
        line = " | ".join(texts)
        yield f"{name}: {line}" if name else line
    for key, item in nested:
        yield from _json_lines(item, " > ".join(filter(None, (name, key))))


def _read_json(path: str) -> Iterator[Part]:
    texts, length = [], 0
    try:
        for text in _json_lines(json.loads(_decode(path)), ""):
            texts.append(text)
            length += len(text)
            if length > MAX_TEXT:
                break  # refused in extract()
    except ValueError:
        raise UnreadableFile("This is not a valid .json file.") from None
    except RecursionError:
        raise UnreadableFile("This .json file is nested too deeply.") from None
    yield Part(None, "\n".join(texts))


READERS = {
    "pdf": _read_pdf,
    "docx": _read_docx,
    "pptx": _read_pptx,
    "xlsx": _read_xlsx,
    "txt": _read_txt,
    "csv": _read_csv,
    "json": _read_json,
    "md": _read_md,
}


def extract(path: str, kind: str) -> list[dict]:
    sections, length = [], 0
    for part in READERS[kind](path):
        length += len(part.text)
        if length > MAX_TEXT:
            raise UnreadableFile(
                "This file has too much text. Split it into smaller files."
            )
        sections += split(part)
    if not sections:
        raise UnreadableFile(
            "No text was found in this file. Scanned pages and pictures cannot be read."
        )
    return sections


def main() -> None:
    # Libraries may quote the document in their warnings: keep that out of logs.
    logging.disable()
    try:
        answer = {"sections": extract(sys.argv[1], sys.argv[2])}
    except UnreadableFile as error:
        answer = {"error": str(error)}
    except Exception as error:  # damaged files fail in many different ways
        print(f"{type(error).__name__}", file=sys.stderr)
        answer = {"error": "This file could not be read. It may be damaged."}
    print(json.dumps(answer))


if __name__ == "__main__":
    main()
