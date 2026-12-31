import io
import threading
import zipfile

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from app import documents, storage
from app.auth import Account
from app.models import (
    AuditLog,
    Base,
    Company,
    Document,
    DocumentKind,
    DocumentSection,
    Role,
    User,
)
from app.tenancy import CompanySession

URL = "/api/documents"
EDITORS = {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}


def office_file(main_type, **parts):
    """The smallest ZIP that looks like a Word, Excel or PowerPoint file."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", f"<x>{main_type}.main+xml</x>")
        for name, content in parts.items():
            archive.writestr(name, content)
    return buffer.getvalue()


DOCX = office_file("wordprocessingml.document")
FILES = {
    "a.pdf": b"%PDF-1.7 ...",
    "a.docx": DOCX,
    "a.xlsx": office_file("spreadsheetml.sheet"),
    "a.pptx": office_file("presentationml.presentation"),
    "a.txt": "Plain text, ताज़ा".encode(),
    "a.csv": "name,price\nBread,5".encode("utf-16"),
    "a.json": b'{"name": "Bread"}',
    "a.md": "# Bread".encode(),
}


@pytest.fixture
def editor(sign_in, two_companies):
    return sign_in(Role.MARKETING_MANAGER, two_companies[0])


def upload(client, name="notes.txt", content=b"Our notes"):
    return client.post(URL, params={"name": name}, content=content)


def stored_files(storage_dir):
    return [path for path in storage_dir.rglob("*") if path.is_file()]


@pytest.mark.parametrize("name", FILES)
def test_upload_download_and_remove(editor, db, storage_dir, two_companies, name):
    response = upload(editor, name, FILES[name])
    assert response.status_code == 201
    document = response.json()
    assert document["name"] == name
    assert document["kind"] == name[2:]
    assert document["size"] == len(FILES[name])
    assert document["status"] == "waiting"
    assert editor.get(URL).json() == [document]
    [path] = stored_files(storage_dir)
    assert path.parent.name == str(two_companies[0].id)
    assert name not in path.name

    file = editor.get(f"{URL}/{document['id']}/file")
    assert file.content == FILES[name]
    assert file.headers["content-disposition"].startswith("attachment")
    assert file.headers["content-type"] == "application/octet-stream"
    assert file.headers["x-content-type-options"] == "nosniff"

    db.add(
        DocumentSection(
            company_id=two_companies[0].id,
            document_id=document["id"],
            position=0,
            text="Private text",
        )
    )
    db.commit()
    assert editor.delete(f"{URL}/{document['id']}").status_code == 204
    assert editor.get(URL).json() == []
    assert editor.delete(f"{URL}/{document['id']}").status_code == 404
    assert stored_files(storage_dir) == []
    assert db.scalar(select(func.count(DocumentSection.id))) == 0
    entries = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()[1:]
    assert [(entry.action, entry.details) for entry in entries] == [
        ("document_uploaded", {"name": name}),
        ("document_removed", {"name": name}),
    ]


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("virus.exe", b"MZ", "type of file"),
        ("page.html", b"<script>", "type of file"),
        ("no-extension", b"text", "type of file"),
        ("old.doc", b"\xd0\xcf\x11\xe0", "type of file"),
        ("empty.txt", b"", "empty"),
        ("program.pdf", b"MZ\x90\0", "not a valid .pdf"),
        ("picture.txt", b"\x89PNG\r\n\0\0", "not a valid .txt"),
        ("picture.md", b"\x89PNG\r\n\0\0", "not a valid .md"),
        ("late.csv", b"a" * 5000 + b"\0", "not a valid .csv"),
        ("text.docx", b"just text", "not a valid .docx"),
        ("sheet.docx", FILES["a.xlsx"], "not a valid .docx"),
        ("zip.docx", DOCX[:-30], "not a valid .docx"),
        ("locked.docx", b"\xd0\xcf\x11\xe0 locked", "password"),
        (
            "macro.docx",
            office_file("ms-word.document.macroEnabled"),
            "not a valid .docx",
        ),
        ("a" * 260 + ".txt", b"text", "name is too long"),
    ],
)
def test_files_that_are_refused(editor, storage_dir, name, content, message):
    response = upload(editor, name, content)
    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert editor.get(URL).json() == []
    assert stored_files(storage_dir) == []


def test_a_small_file_that_unpacks_into_a_huge_one_is_refused(editor, monkeypatch):
    monkeypatch.setattr(storage, "MAX_UNPACKED_BYTES", 1000)
    bomb = office_file("wordprocessingml.document", big="0" * 100_000)
    assert len(bomb) < 1000
    response = upload(editor, "bomb.docx", bomb)
    assert response.status_code == 400
    assert "unpacked" in response.json()["detail"]


def test_a_large_file_is_stopped_at_the_limit(editor, storage_dir, monkeypatch):
    monkeypatch.setattr(storage, "MAX_FILE_BYTES", 1000)
    assert upload(editor, content=b"a" * 1000).status_code == 201
    sent = []

    def endless():
        for _ in range(1000):
            sent.append(1)
            yield b"a" * 400

    response = editor.post(URL, params={"name": "big.txt"}, content=endless())
    assert response.status_code == 413
    assert len(stored_files(storage_dir)) == 1


def test_a_company_has_limited_space(
    editor, sign_in, two_companies, storage_dir, monkeypatch
):
    monkeypatch.setattr(storage, "MAX_COMPANY_BYTES", 1000)
    first = upload(editor, content=b"a" * 600).json()
    full = upload(editor, content=b"a" * 401)
    assert full.status_code == 409
    assert "200 MB" in full.json()["detail"]
    assert len(stored_files(storage_dir)) == 1

    # Another company has its own space, and removing a file makes room.
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert upload(other, content=b"a" * 900).status_code == 201
    editor.delete(f"{URL}/{first['id']}")
    assert upload(editor, content=b"a" * 401).status_code == 201


@pytest.mark.parametrize(
    ("sent", "saved"),
    [
        ("../../../evil.txt", "evil.txt"),
        ("C:\\Windows\\evil.txt", "evil.txt"),
        ("line\r\nSet-Cookie: x.txt", "lineSet-Cookie: x.txt"),
        ("\u202egnp.txt", "gnp.txt"),
        ("मेन्यू 2026.TXT", "मेन्यू 2026.TXT"),
    ],
)
def test_file_names_are_harmless(editor, storage_dir, sent, saved):
    document = upload(editor, sent).json()
    assert document["name"] == saved
    assert len(stored_files(storage_dir)) == 1
    file = editor.get(f"{URL}/{document['id']}/file")
    assert file.status_code == 200
    assert "set-cookie" not in file.headers


@pytest.mark.parametrize("role", [*Role, None])
def test_who_may_see_and_change(sign_in, two_companies, editor, storage_dir, role):
    """All five roles. None is the Super Admin."""
    document = upload(editor).json()
    client = sign_in(role, two_companies[0])
    can_see = 403 if role is None else 200
    assert client.get(URL).status_code == can_see
    assert client.get(f"{URL}/{document['id']}/file").status_code == can_see
    expected = 201 if role in EDITORS else 403
    assert upload(client).status_code == expected
    assert len(stored_files(storage_dir)) == (2 if role in EDITORS else 1)
    expected = 204 if role in EDITORS else 403
    assert client.delete(f"{URL}/{document['id']}").status_code == expected


def test_another_company_sees_and_reaches_nothing(
    editor, sign_in, two_companies, storage_dir
):
    document = upload(editor).json()
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.get(URL).json() == []
    assert other.get(f"{URL}/{document['id']}/file").status_code == 404
    assert other.delete(f"{URL}/{document['id']}").status_code == 404
    assert len(stored_files(storage_dir)) == 1


def test_visitors_cannot_upload(browser, storage_dir):
    assert upload(browser()).status_code == 401
    assert stored_files(storage_dir) == []


def test_a_file_in_use_is_not_half_removed(editor, storage_dir):
    document = upload(editor).json()
    [path] = stored_files(storage_dir)
    with path.open("rb"):  # Windows does not remove open files
        response = editor.delete(f"{URL}/{document['id']}")
    if response.status_code == 409:
        assert editor.get(URL).json() == [document]
        assert editor.delete(f"{URL}/{document['id']}").status_code == 204
    assert editor.get(URL).json() == []
    assert stored_files(storage_dir) == []


def test_a_file_that_is_gone_from_the_disk(editor, storage_dir):
    document = upload(editor).json()
    stored_files(storage_dir)[0].unlink()
    missing = editor.get(f"{URL}/{document['id']}/file")
    assert missing.status_code == 404
    assert "missing" in missing.json()["detail"]
    assert editor.delete(f"{URL}/{document['id']}").status_code == 204


def test_simultaneous_uploads_cannot_pass_the_limit_together(test_engine, monkeypatch):
    """Uses real connections, so it saves data and removes it again."""
    monkeypatch.setattr(storage, "MAX_COMPANY_BYTES", 1000)
    with CompanySession(test_engine, expire_on_commit=False) as setup:
        company = Company(name="Full")
        user = User(email="full@example.com", full_name="Full", password_hash="x")
        setup.add_all([company, user])
        setup.commit()
    ready = threading.Barrier(4)
    results = []

    def save(number):
        with CompanySession(test_engine, expire_on_commit=False) as db:
            db.enter_company(company.id)
            db.scalar(select(func.count(Document.id)))  # an old view of the data
            document = Document(
                name="a.txt",
                kind=DocumentKind.TXT,
                size=600,
                storage_key=str(number),
                uploaded_by_id=user.id,
            )
            account = Account(user, company, Role.COMPANY_ADMIN)
            ready.wait(10)
            try:
                documents._save(db, document, account, None)
                results.append("saved")
            except HTTPException as error:
                results.append(error.status_code)

    try:
        threads = [threading.Thread(target=save, args=(n,)) for n in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert sorted(results, key=str) == [409, 409, 409, "saved"]
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))
