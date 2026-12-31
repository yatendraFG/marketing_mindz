"""Reads real files of every kind, made by the test itself."""

import csv
import io
import json
import subprocess
from datetime import datetime

import pytest
from docx import Document as WordFile
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfReader, PdfWriter
from sqlalchemy import create_engine, delete, select

import worker
from app import extraction, storage
from app.database import engine as app_engine
from app.embeddings import ModelUnavailable
from app.models import (
    Base,
    Company,
    Document,
    DocumentKind,
    DocumentSection,
    DocumentStatus,
    Role,
    User,
)
from app.tenancy import CompanySession


def pdf(*pages):
    """A small PDF with one line of text on each page."""
    objects = ["<</Type/Catalog/Pages 2 0 R>>", None]
    objects.append("<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>")
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(f"<</Length {len(stream)}>>stream\n{stream}\nendstream")
        objects.append(
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]"
            f"/Resources<</Font<</F1 3 0 R>>>>/Contents {len(objects)} 0 R>>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(kids)}]>>"
    data, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj{body}endobj\n".encode()
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    return data + (
        f"xref\n0 {size}\n0000000000 65535 f \n{table}"
        f"trailer<</Size {size}/Root 1 0 R>>\nstartxref\n{len(data)}\n%%EOF"
    ).encode()


def saved(file):
    buffer = io.BytesIO()
    file.save(buffer)
    return buffer.getvalue()


def word():
    file = WordFile()
    file.add_paragraph("We bake bread.")
    file.add_heading("Prices", 1)
    table = file.add_table(2, 2)
    for cell, text in zip(table._cells, ["Item", "Price", "Bread", "5"], strict=True):
        cell.text = text
    file.add_paragraph("Valid all year.")
    return saved(file)


def excel():
    book = Workbook()
    sheet = book.active
    sheet.title = "Shops"
    sheet.append(["City", "Opened", "Staff"])
    sheet.append(["Pune", datetime(2026, 3, 1), 5.0])
    sheet.append([None, None, None])
    sheet.append(["Delhi", None, 7.5])
    book.create_sheet("Empty")
    return saved(book)


def powerpoint():
    show = Presentation()
    slide = show.slides.add_slide(show.slide_layouts[5])
    slide.shapes.title.text = "Our goals"
    group = slide.shapes.add_group_shape()
    box = group.shapes.add_textbox(0, 0, Inches(1), Inches(1))
    box.text_frame.text = "Inside a group"
    slide.notes_slide.notes_text_frame.text = "Said aloud"
    show.slides.add_slide(show.slide_layouts[6])
    slide = show.slides.add_slide(show.slide_layouts[6])
    table = slide.shapes.add_table(1, 2, 0, 0, Inches(2), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "Growth", "20%"
    return saved(show)


FILES = {
    "pdf": (pdf("First page", "", "Third page"), [
        ("Page 1", "First page"),
        ("Page 3", "Third page"),
    ]),
    "docx": (word(), [
        (None, "We bake bread."),
        ("Prices", "Prices\nItem | Price\nBread | 5\nValid all year."),
    ]),
    "xlsx": (excel(), [
        ("Sheet Shops", "City | Opened | Staff\nPune | 2026-03-01 | 5\nDelhi | 7.5"),
    ]),
    "pptx": (powerpoint(), [
        ("Slide 1", "Our goals\nInside a group\nSaid aloud"),
        ("Slide 3", "Growth | 20%"),
    ]),
    "txt": ("ताज़ा  bread\r\n\r\n\0every\tday".encode(), [
        (None, "ताज़ा bread\nevery day"),
    ]),
    "csv": ("name;price\nBread;5\n\"Two\nlines\";6\n".encode("utf-16"), [
        (None, "name | price\nBread | 5\nTwo lines | 6"),
    ]),
    "json": (json.dumps({
        "shop": "Pune",
        "open": True,
        "closed": None,
        "products": [
            {"name": "ताज़ा bread", "price": 5.0, "tags": ["new", "soft"]},
            {"name": "Cake"},
        ],
    }).encode(), [
        (None, "shop: Pune | open: True\nproducts: name: ताज़ा bread | price: 5\n"
        "products > tags: new | soft\nproducts: name: Cake"),
    ]),
    "md": ("Before\n\n# Prices #\n- Bread **5**\n```\n# no heading\n```\n## Offers\n"
           "#hashtag".encode(), [
        (None, "Before"),
        ("Prices", "Prices\n- Bread **5**\n# no heading"),
        ("Offers", "Offers\n#hashtag"),
    ]),
}  # fmt: skip


def read(tmp_path, kind, content):
    path = tmp_path / "file"
    path.write_bytes(content)
    return extraction.extract(str(path), kind)


@pytest.mark.parametrize("kind", FILES)
def test_text_and_source_of_every_kind(tmp_path, kind):
    content, expected = FILES[kind]
    sections = read(tmp_path, kind, content)
    assert [(s["location"], s["text"]) for s in sections] == expected


def test_old_windows_text(tmp_path):
    [section] = read(tmp_path, "txt", "Café – €5".encode("cp1252"))
    assert section["text"] == "Café – €5"


def test_long_text_is_split_without_losing_a_word(tmp_path):
    words = [f"word{n}" for n in range(3000)]
    text = " ".join(words[:1000]) + ". " + " ".join(words[1000:]) + "\n" + "x" * 2500
    sections = read(tmp_path, "txt", text.encode())
    assert max(len(s["text"]) for s in sections) <= extraction.MAX_SECTION
    found = " ".join(s["text"] for s in sections).replace("\n", " ").split()
    assert [w.strip(".") for w in found if w.startswith("word")] == words
    assert sum(len(w) for w in found if w.startswith("x")) == 2500


def test_every_section_of_a_table_repeats_the_column_names(tmp_path):
    buffer = io.StringIO()
    csv.writer(buffer).writerows([["Name", "Town"]] + [["Someone", "Pune"]] * 300)
    sections = read(tmp_path, "csv", buffer.getvalue().encode())
    assert len(sections) > 3
    assert all(s["text"].startswith("Name | Town\nSomeone") for s in sections)
    assert sum(s["text"].count("Someone") for s in sections) == 300


def protected_pdf():
    writer = PdfWriter(PdfReader(io.BytesIO(pdf("Secret"))))
    writer.encrypt("password", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("kind", "content", "message"),
    [
        ("pdf", pdf(""), "No text was found"),
        ("pdf", protected_pdf(), "protected with a password"),
        ("txt", b" \n ", "No text was found"),
        ("txt", b"a" * (extraction.MAX_TEXT + 1), "too much text"),
        ("csv", b"a,b\n" * 1_000_000, "too much text"),
        ("json", b'{"a": 1', "not a valid .json"),
        ("json", b"[" * 100_000, "nested too deeply"),
        ("json", b"{}", "No text was found"),
        ("json", b'["' + b"a" * (extraction.MAX_TEXT + 1) + b'"]', "too much text"),
    ],
)
def test_files_that_cannot_be_used(tmp_path, kind, content, message):
    with pytest.raises(extraction.UnreadableFile, match=message):
        read(tmp_path, kind, content)


@pytest.mark.parametrize("kind", FILES)
def test_reading_in_a_separate_program(tmp_path, caplog, kind):
    """The way the worker does it, with a file name like the stored ones."""
    path = tmp_path / storage.new_key()
    path.write_bytes(FILES[kind][0])
    answer = worker.read_file(path, DocumentKind(kind))
    assert [(s["location"], s["text"]) for s in answer["sections"]] == FILES[kind][1]
    assert caplog.text == ""


def test_a_damaged_file_gets_a_clear_answer(tmp_path):
    path = tmp_path / "file"
    path.write_bytes(b"%PDF-1.4 and then nothing useful")
    answer = worker.read_file(path, DocumentKind.PDF)
    assert "damaged" in answer["error"]


def test_a_crash_or_a_slow_file_does_not_stop_the_worker(tmp_path, monkeypatch):
    path = tmp_path / "file"
    path.write_bytes(b"text")

    def crash(*args, **kwargs):
        return subprocess.CompletedProcess(args, 1, stdout=b"", stderr=b"MemoryError")

    monkeypatch.setattr(subprocess, "run", crash)
    assert "damaged" in worker.read_file(path, DocumentKind.TXT)["error"]
    monkeypatch.undo()
    monkeypatch.setattr(worker, "SECONDS_PER_FILE", 0.01)
    assert "too long" in worker.read_file(path, DocumentKind.TXT)["error"]


# The worker with the database


@pytest.fixture
def waiting(test_engine, storage_dir, monkeypatch):
    """Two companies with a waiting document each. Saved, and removed again."""
    monkeypatch.setattr(worker, "engine", test_engine)
    monkeypatch.setattr(
        worker, "embed_in_separate_program", lambda texts: [b"1234"] * len(texts)
    )
    documents = []
    with CompanySession(test_engine, expire_on_commit=False) as db:
        user = User(email="w@example.com", full_name="W", password_hash="x")
        companies = [Company(name="First"), Company(name="Second")]
        db.add_all([user, *companies])
        db.commit()
    for company in companies:
        with CompanySession(test_engine, expire_on_commit=False) as db:
            db.enter_company(company.id)
            text = f"Text of {company.name}".encode()
            document = Document(
                name="a.txt",
                kind=DocumentKind.TXT,
                size=len(text),
                storage_key=storage.new_key(),
                uploaded_by_id=user.id,
            )
            db.add(document)
            db.commit()
        path = storage.path_of(company.id, document.storage_key)
        path.parent.mkdir(parents=True)
        path.write_bytes(text)
        documents.append(document)
    yield documents
    with test_engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(delete(table))


def everything(test_engine):
    with test_engine.connect() as connection:
        documents = connection.execute(
            select(Document.status, Document.error).order_by(Document.id)
        ).all()
        sections = connection.execute(
            select(
                DocumentSection.company_id,
                DocumentSection.document_id,
                DocumentSection.text,
            ).order_by(DocumentSection.id)
        ).all()
    return documents, sections


def test_the_worker_reads_what_is_waiting(test_engine, waiting):
    first, second = waiting
    worker.do_waiting_work()
    documents, sections = everything(test_engine)
    assert documents == [(DocumentStatus.READY, None)] * 2
    # Each text belongs to the company of its document.
    assert sections == [
        (first.company_id, first.id, "Text of First"),
        (second.company_id, second.id, "Text of Second"),
    ]
    worker.do_waiting_work()  # nothing is read twice
    assert everything(test_engine)[1] == sections


def test_a_failed_document_does_not_hold_up_the_next_one(test_engine, waiting):
    first, _ = waiting
    storage.path_of(first.company_id, first.storage_key).unlink()
    worker.do_waiting_work()
    documents, sections = everything(test_engine)
    assert documents[0] == (
        DocumentStatus.FAILED,
        "The file is missing on the server PC.",
    )
    assert documents[1].status is DocumentStatus.READY
    assert [section.text for section in sections] == ["Text of Second"]


def test_documents_wait_while_the_model_is_missing(test_engine, waiting, monkeypatch):
    def missing(texts):
        raise ModelUnavailable("offline")

    pauses = []
    monkeypatch.setattr(worker.time, "sleep", pauses.append)
    with monkeypatch.context() as offline:
        offline.setattr(worker, "embed_in_separate_program", missing)
        worker.do_waiting_work()
    documents, sections = everything(test_engine)
    assert DocumentStatus.FAILED not in [document.status for document in documents]
    assert (sections, len(pauses)) == ([], 1)
    worker.do_waiting_work()
    assert everything(test_engine)[0] == [(DocumentStatus.READY, None)] * 2


def test_work_left_behind_by_a_crash_is_done_again(test_engine, waiting):
    with test_engine.begin() as connection:
        connection.execute(
            Document.__table__.update().values(status=DocumentStatus.READING)
        )
    worker.do_waiting_work()
    assert everything(test_engine)[0] == [(DocumentStatus.READY, None)] * 2


def test_two_workers_do_not_read_at_the_same_time(test_engine, waiting):
    with worker.only_worker() as allowed:
        assert allowed
        worker.do_waiting_work()  # a second worker leaves it alone
        assert everything(test_engine)[0][0].status is DocumentStatus.WAITING
    worker.do_waiting_work()
    assert everything(test_engine)[0][0].status is DocumentStatus.READY


def test_the_tests_do_not_disturb_the_real_worker(waiting, monkeypatch):
    with worker.only_worker() as tests:
        monkeypatch.setattr(
            worker, "engine", create_engine(app_engine.url.set(database="mysql"))
        )
        with worker.only_worker() as other_database:
            assert tests and other_database


def test_a_document_removed_while_it_is_read(test_engine, waiting, monkeypatch):
    first, second = waiting
    real = worker.read_file

    def remove_then_read(path, kind):
        answer = real(path, kind)
        with test_engine.begin() as connection:
            connection.execute(delete(Document).where(Document.id == first.id))
        return answer

    monkeypatch.setattr(worker, "read_file", remove_then_read)
    worker.do_waiting_work()
    assert [section.document_id for section in everything(test_engine)[1]] == [
        second.id
    ]


def test_mysql_being_off_does_not_stop_the_worker(monkeypatch, caplog):
    off = create_engine("mysql+pymysql://user:secret-word@127.0.0.1:1/none")
    monkeypatch.setattr(worker, "engine", off)
    worker.do_waiting_work()
    assert "MySQL problem" in caplog.text
    assert "secret-word" not in caplog.text


# Reading and switching off sections


@pytest.fixture
def document(db, two_companies, sign_in):
    editor = sign_in(Role.MARKETING_MANAGER, two_companies[0])
    url = "/api/documents"
    document_id = editor.post(url, params={"name": "a.txt"}, content=b"x").json()["id"]
    db.add_all(
        DocumentSection(
            company_id=two_companies[0].id,
            document_id=document_id,
            position=position,
            location="Page 1",
            text=f"Text {position}",
        )
        for position in range(1, 4)
    )
    db.commit()
    return editor, f"{url}/{document_id}/sections"


def test_sections_come_in_order_and_page_by_page(document):
    editor, url = document
    first = editor.get(url, params={"limit": 2}).json()
    assert [section["position"] for section in first] == [1, 2]
    assert first[0] | {"id": 0} == {
        "id": 0,
        "position": 1,
        "location": "Page 1",
        "text": "Text 1",
        "is_used": True,
    }
    rest = editor.get(url, params={"after": 2}).json()
    assert [section["text"] for section in rest] == ["Text 3"]


@pytest.mark.parametrize("role", [*Role, None])
def test_who_may_switch_off_a_section(document, sign_in, two_companies, role):
    editor, url = document
    section = f"{url}/{editor.get(url).json()[0]['id']}"
    client = sign_in(role, two_companies[0])
    assert client.get(url).status_code == (403 if role is None else 200)
    allowed = role in {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}
    changed = client.patch(section, json={"is_used": False})
    assert changed.status_code == (200 if allowed else 403)
    assert editor.get(url).json()[0]["is_used"] is not allowed


def test_another_company_cannot_reach_sections(document, sign_in, two_companies):
    editor, url = document
    section = f"{url}/{editor.get(url).json()[0]['id']}"
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.get(url).status_code == 404
    assert other.patch(section, json={"is_used": False}).status_code == 404

    # Not through a document of their own either.
    own = other.post("/api/documents", params={"name": "b.txt"}, content=b"x").json()
    sneaky = f"/api/documents/{own['id']}/sections/{section.rsplit('/', 1)[1]}"
    assert other.patch(sneaky, json={"is_used": False}).status_code == 404
    assert editor.get(url).json()[0]["is_used"] is True
