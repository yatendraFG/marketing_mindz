"""Reads websites from a small server that the test itself starts."""

import gzip
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import delete, select

import worker
from app import website
from app.models import (
    AuditLog,
    Base,
    BusinessProfile,
    Company,
    Document,
    DocumentKind,
    DocumentSection,
    DocumentStatus,
    Role,
    User,
)
from app.tenancy import CompanySession

HOME = "http://bakery.example/"
REAL_CONNECT = website._connect


def page(text, *links, title="Bakery"):
    links = "".join(f'<li><a href="{link}">Link</a></li>' for link in links)
    return (
        f"<html><head><title>{title}</title></head><body><nav><ul>{links}</ul></nav>"
        f"<main><h1>{title}</h1><p>{text}</p></main></body></html>"
    )


class Site(dict):
    """Pages by address without http://. A page is a text, or (status, headers,
    content). Everything else is a 404.
    """

    def __init__(self):
        self.asked = []


@pytest.fixture
def site(monkeypatch):
    site = Site()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            address = self.headers["Host"] + self.path
            site.asked.append(address)
            status, headers, content = 404, {}, "Not here"
            if address in site:
                found = site[address]
                status, headers, content = (
                    found if isinstance(found, tuple) else (200, {}, found)
                )
            content = content if isinstance(content, bytes) else content.encode()
            self.send_response(status)
            for name, value in ({"Content-Type": "text/html"} | headers).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Every name leads to the test server. The real check is tested separately.
    monkeypatch.setattr(
        website,
        "_connect",
        lambda host, port: socket.create_connection(server.server_address, 5),
    )
    monkeypatch.setattr(website, "SECONDS_BETWEEN_REQUESTS", 0)
    yield site
    server.shutdown()
    server.server_close()


def locations(sections):
    return [section["location"].removeprefix("http://") for section in sections]


# Only public addresses


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # secrets of cloud servers
        "100.64.0.1",
        "192.0.0.1",
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
        "2001::1",
        "2001:db8::1",
    ],
)
def test_private_addresses_are_never_opened(monkeypatch, address):
    opened = []
    monkeypatch.setattr(socket, "create_connection", lambda *args: opened.append(args))
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 80))]
    )
    with pytest.raises(website.UnreadableWebsite, match="not a public website"):
        website.read(HOME)
    assert opened == []


def test_one_private_address_among_public_ones_is_enough_to_refuse(monkeypatch):
    found = [(0, 0, 0, "", (address, 80)) for address in ("93.184.216.34", "10.0.0.1")]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: found)
    with pytest.raises(website.UnreadableWebsite, match="not a public website"):
        website.read(HOME)


@pytest.mark.parametrize("address", ["93.184.216.34", "2606:4700::1111"])
def test_the_checked_address_is_the_one_that_is_opened(monkeypatch, address):
    lookups, opened = [], []

    def look_up(*args, **kwargs):
        lookups.append(args)
        return [(0, 0, 0, "", (address, 80))]

    monkeypatch.setattr(socket, "getaddrinfo", look_up)
    monkeypatch.setattr(
        socket, "create_connection", lambda target, timeout: opened.append(target)
    )
    website._connect("bakery.example", 80)
    assert opened == [(address, 80)]
    assert len(lookups) == 1


@pytest.mark.parametrize(
    "host", ["localhost", "127.0.0.1", "2130706433", "0x7f.1", "[::1]"]
)
def test_this_pc_is_refused_in_the_separate_program(host):
    """The way the worker does it, with nothing replaced."""
    answer = worker.read_website(f"http://{host}/")
    assert set(answer) == {"error"}
    assert "not a public website" in answer["error"] or "not found" in answer["error"]


def test_a_redirect_to_this_pc_is_refused(site, monkeypatch):
    to_test_server = website._connect
    monkeypatch.setattr(
        website,
        "_connect",
        lambda host, port: (
            to_test_server if host == "bakery.example" else REAL_CONNECT
        )(host, port),
    )
    for target in ("http://127.0.0.1/", "http://localhost/", "file:///C:/x", "//x:81/"):
        site["bakery.example/"] = (302, {"Location": target}, "")
        with pytest.raises(website.UnreadableWebsite):
            website.read(HOME)
    # robots.txt may be somewhere else, but not on this PC either.
    site["bakery.example/"] = page("Bread")
    site["bakery.example/robots.txt"] = (302, {"Location": "http://127.0.0.1/"}, "")
    with pytest.raises(website.UnreadableWebsite, match="not a public website"):
        website.read(HOME)


# Addresses


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        ("about", "https://a.example/shop/about"),
        ("../x/#top", "https://a.example/x/"),
        ("//B.example", "https://b.example/"),
        ("/p?utm_source=x&id=1&gclid=2#y", "https://a.example/p?id=1"),
        ("/p?utm_source=x", "https://a.example/p"),
        ("/ताज़ा bread", "https://a.example/%E0%A4%A4%E0%A4%BE%E0%A4%9C%E0%A4%BC%E0%A4%BE%20bread"),
        ("https://bücher.example/", "https://xn--bcher-kva.example/"),
        ("https://a.example:443/x", "https://a.example/x"),
        ("https://a.example:8443/x", None),
        ("https://user:secret@a.example/", None),
        ("mailto:a@a.example", None),
        ("javascript:alert(1)", None),
        ("tel:123", None),
        ("https://[broken", None),
        ("/" + "a" * 500, None),
    ],
)  # fmt: skip
def test_addresses_are_cleaned(link, expected):
    assert website.clean_address(link, "https://a.example/shop/") == expected


# robots.txt


@pytest.mark.parametrize(
    ("text", "path", "allowed"),
    [
        ("", "/", True),
        ("User-agent: *\nDisallow: /", "/x", False),
        ("User-agent: *\nDisallow:", "/x", True),
        ("User-agent: *\nDisallow: /a\nAllow: /a/b", "/a/b/c", True),
        ("User-agent: *\nDisallow: /a\nAllow: /a/b", "/a/c", False),
        ("User-agent: *\nAllow: /a\nDisallow: /a", "/a", True),
        ("User-agent: *\nDisallow: /*.php$", "/x/y.php", False),
        ("User-agent: *\nDisallow: /*.php$", "/x/y.php5", True),
        ("User-agent: *\nDisallow: /x$", "/x", False),
        ("User-agent: *\nDisallow: /x$", "/xy", True),
        ("User-agent: *\nDisallow: /*?sort=", "/list?sort=a", False),
        ("User-agent: *\nDisallow: /caf%c3%a9", "/caf%C3%A9", False),
        ("User-agent: *\nDisallow: /café", "/caf%C3%A9", False),
        ("User-agent: Other\nDisallow: /", "/x", True),
        ("User-agent: *\nDisallow: /\n\nUser-agent: marketmindbot\nAllow: /", "/", True),
        ("User-agent: MarketMindBot/2\nUser-agent: Other\nDisallow: /", "/x", False),
        ("user-AGENT : * # all\n DISALLOW : /x # no", "/x", False),
        ("User-agent: *\nCrawl-delay: 5\n\nUser-agent: *\nDisallow: /x", "/x", False),
        ("Disallow: /", "/x", True),
        ("<html>Not a real robots file</html>", "/x", True),
    ],
)  # fmt: skip
def test_robots_rules(text, path, allowed):
    rules = website.read_rules(text)
    assert rules.allow(f"https://a.example{path}") is allowed


def test_the_pause_that_a_website_asks_for():
    assert website.read_rules("User-agent: *\nCrawl-delay: 7.5").delay == 7.5
    for value in ("0", "-5", "nan", "inf", "soon"):
        rules = website.read_rules(f"User-agent: *\nCrawl-delay: {value}")
        assert rules.delay == website.SECONDS_BETWEEN_REQUESTS


def test_many_stars_do_not_take_forever():
    rules = website.read_rules("User-agent: *\nDisallow: /" + "*a" * 200 + "$")
    assert rules.allow("https://a.example/" + "a" * 199 + "b" * 200)


def test_forbidden_pages_are_not_asked_for(site):
    site["bakery.example/robots.txt"] = "User-agent: *\nDisallow: /private"
    site["bakery.example/"] = page("Bread", "/private", "/moved", "/open")
    site["bakery.example/private"] = page("Secret")
    site["bakery.example/moved"] = (301, {"Location": "/private"}, "")
    site["bakery.example/open"] = page("Open every day")
    assert locations(website.read(HOME)) == ["bakery.example/", "bakery.example/open"]
    assert "bakery.example/private" not in site.asked


@pytest.mark.parametrize(
    ("robots", "message"),
    [("User-agent: *\nDisallow: /", "does not allow"), ((503, {}, ""), "problem")],
)
def test_a_website_that_must_not_be_read(site, robots, message):
    site["bakery.example/robots.txt"] = robots
    site["bakery.example/"] = page("Bread")
    with pytest.raises(website.UnreadableWebsite, match=message):
        website.read(HOME)
    assert site.asked == ["bakery.example/robots.txt"]


# Reading


def test_reads_the_pages_of_one_site_with_their_address(site):
    site["bakery.example/"] = page(
        "We bake bread in Pune.",
        "/about#team",
        "about/",
        "http://www.bakery.example/prices",
        "http://other.example/",
        "/photo.JPG",
        "/missing",
        "/data",
        "mailto:a@b.example",
    )
    site["bakery.example/about"] = page("Started in 1990.", "/", "/deep", title="About")
    site["www.bakery.example/prices"] = page(
        "</p><table><tr><td>Bread</td><td>180</td></tr></table><p>", title="Prices"
    )
    site["bakery.example/data"] = (200, {"Content-Type": "application/json"}, "{}")
    site["bakery.example/deep"] = page("Our history is long.", title="History")
    site["other.example/"] = page("Not ours")
    sections = website.read(HOME)
    assert locations(sections) == [
        "bakery.example/",
        "bakery.example/about",
        "www.bakery.example/prices",
        "bakery.example/deep",
    ]
    texts = [section["text"] for section in sections]
    assert texts[0].startswith("Bakery\n")
    assert "We bake bread in Pune." in texts[0]
    assert "Link" not in texts[0]  # the menu
    assert "Bread" in texts[2] and "180" in texts[2]
    assert not any("other" in address or "JPG" in address for address in site.asked)
    assert len(site.asked) == len(set(site.asked))


def test_redirects_within_the_site(site):
    site["bakery.example/"] = (301, {"Location": "http://www.bakery.example/en"}, "")
    site["www.bakery.example/en"] = page("Fresh bread", "http://bakery.example/", "/en/")
    assert locations(website.read(HOME)) == ["www.bakery.example/en"]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ((301, {"Location": "http://shop.example/"}, ""), r"another website \(shop"),
        ((302, {"Location": "/"}, ""), "too many times"),
        ((404, {}, page("x")), "error 404"),
        ((500, {}, page("x")), "error 500"),
        ((403, {}, page("x")), "does not let programs"),
        ((200, {"Content-Type": "application/pdf"}, "%PDF"), "no web page"),
        ("", "No text was found"),
        ('<div id="root"></div><script>text()</script>'
         "<noscript>Please enable JavaScript to use this app.</noscript>", "JavaScript"),
    ],
)  # fmt: skip
def test_websites_that_cannot_be_read(site, answer, message):
    site["bakery.example/"] = answer
    with pytest.raises(website.UnreadableWebsite, match=message):
        website.read(HOME)
    assert "shop.example/" not in site.asked


def test_at_most_20_pages(site):
    site["bakery.example/"] = page("Start", *(f"/{n}" for n in range(100)))
    for number in range(100):
        site[f"bakery.example/{number}"] = page(f"Page number {number}")
    assert len(website.read(HOME)) == website.MAX_PAGES
    assert len(site.asked) == website.MAX_PAGES + 1  # and robots.txt
    assert len(website.read(HOME, 10)) == 10


def test_articles_take_turns_with_other_pages(site):
    others = [f"/{n}" for n in range(9)]
    site["bakery.example/"] = page("Start", *others, "/blog")
    site["bakery.example/blog"] = page("Blog", "/blog/a", "/2027/01/b", "/blogger")
    for path in [*others, "/blog/a", "/2027/01/b", "/blogger"]:
        site[f"bakery.example{path}"] = page(f"Page {path}")
    found = [name.partition("/")[2] for name in locations(website.read(HOME, 7, True))]
    assert found == ["", "blog", "0", "blog/a", "1", "2027/01/b", "2"]
    # The company's own website is read as before.
    found = [name.partition("/")[2] for name in locations(website.read(HOME, 4))]
    assert found == ["", "0", "1", "2"]


def test_many_broken_links_come_to_an_end(site):
    site["bakery.example/"] = page("Start", *(f"/{n}" for n in range(100)))
    assert len(website.read(HOME)) == 1
    assert len(site.asked) == website.MAX_REQUESTS + 1


def test_the_time_limit_keeps_what_was_read(site, monkeypatch):
    site["bakery.example/robots.txt"] = "User-agent: *\nCrawl-delay: 100"
    site["bakery.example/"] = page("Start", "/next")
    site["bakery.example/next"] = page("Never read")
    now = [0.0]
    monkeypatch.setattr(website.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(
        website.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)
    )
    monkeypatch.setattr(website, "SECONDS_IN_TOTAL", 90)
    assert locations(website.read(HOME)) == ["bakery.example/"]


def test_the_pause_between_requests(site, monkeypatch):
    site["bakery.example/"] = page("Start", "/next")
    site["bakery.example/next"] = page("Next")
    pauses = []
    monkeypatch.setattr(website, "SECONDS_BETWEEN_REQUESTS", 1.0)
    monkeypatch.setattr(website.time, "sleep", pauses.append)
    website.read(HOME)
    assert len(pauses) == 3
    assert pauses[0] == 0 and min(pauses[1:]) > 0.5


def test_huge_and_packed_pages(site, monkeypatch):
    monkeypatch.setattr(website, "MAX_PAGE_BYTES", 20_000)
    huge = "<p>Bread for everyone.</p>" + "é" * 1_000_000
    site["bakery.example/"] = page("Start", "/huge", "/packed", "/broken")
    site["bakery.example/huge"] = huge
    packed = {"Content-Encoding": "gzip"}
    site["bakery.example/packed"] = (200, packed, gzip.compress(huge.encode()))
    site["bakery.example/broken"] = (200, packed, b"not gzip")
    for address in ("bakery.example/huge", "bakery.example/packed"):
        answer, _ = website._request(f"http://{address}")
        assert len(answer.body) == 20_000
    assert "Start" in website.read(HOME)[0]["text"]


@pytest.mark.parametrize(
    ("content_type", "start", "encoding"),
    [
        ("text/html; charset=ISO-8859-1", "", "latin-1"),
        ("text/html", '<meta charset="windows-1252">', "cp1252"),
        ("text/html", "", "utf-8"),
        ("text/html; charset=nonsense", "", "utf-8"),
        ("text/html; charset=zlib", "", "cp1252"),
        ("text/html", '<?xml version="1.0" encoding="utf-8"?>', "utf-8"),
    ],
)
def test_letters_of_every_encoding(site, content_type, start, encoding):
    content = (start + page("Our café is open every day.")).encode(encoding)
    site["bakery.example/"] = (200, {"Content-Type": content_type}, content)
    assert "Our café is open" in website.read(HOME)[0]["text"]


def test_a_website_that_is_off(monkeypatch):
    def off(host, port):
        raise ConnectionRefusedError

    monkeypatch.setattr(website, "_connect", off)
    with pytest.raises(website.UnreadableWebsite, match="could not be reached"):
        website.read(HOME)


# Asking for it


URL = "/api/knowledge/website"


@pytest.fixture
def editor(sign_in, two_companies):
    client = sign_in(Role.MARKETING_MANAGER, two_companies[0])
    set_website(client, "bakery.example")
    return client


def set_website(client, address):
    profile = client.get("/api/profile").json()
    response = client.put("/api/profile", json=profile | {"website": address})
    assert response.status_code == 200


def set_status(db, status):
    db.execute(Document.__table__.update().values(status=status))
    db.commit()


def test_the_website_of_the_profile_waits_for_the_worker(editor, db):
    response = editor.post(URL)
    assert response.status_code == 202
    document = response.json()
    assert document["name"] == "bakery.example"
    assert document["url"] == "https://bakery.example/"
    assert (document["kind"], document["status"]) == ("website", "waiting")
    assert editor.get("/api/documents").json() == [document]
    entry = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())).first()
    assert entry.action == "website_read_requested"
    assert entry.details == {"name": "bakery.example"}

    # Asking again while it waits or is read changes nothing.
    for status in ("waiting", "reading"):
        set_status(db, status)
        assert editor.post(URL).json() == document | {"status": status}


def test_a_website_is_read_again_only_when_asked(editor, db):
    first = editor.post(URL).json()
    set_status(db, DocumentStatus.READY)
    assert editor.get("/api/documents").json()[0]["status"] == "ready"
    again = editor.post(URL).json()
    assert (again["id"], again["status"]) == (first["id"], "waiting")
    assert again["created_at"] > first["created_at"]


@pytest.mark.parametrize(
    ("address", "sections"), [("other.example", 0), ("www.bakery.example/en", 1)]
)
def test_another_website_replaces_the_old_text(
    editor, db, two_companies, address, sections
):
    document = editor.post(URL).json()
    db.add(
        DocumentSection(
            company_id=two_companies[0].id,
            document_id=document["id"],
            position=1,
            text="Old",
        )
    )
    set_status(db, DocumentStatus.READING)
    set_website(editor, address)
    assert editor.post(URL).status_code == 409
    set_status(db, DocumentStatus.READY)
    assert editor.post(URL).json()["id"] == document["id"]
    assert len(editor.get(f"/api/documents/{document['id']}/sections").json()) == (
        sections
    )


def test_a_website_can_be_removed_but_not_downloaded(editor):
    url = f"/api/documents/{editor.post(URL).json()['id']}"
    assert editor.get(f"{url}/file").status_code == 404
    assert editor.delete(url).status_code == 204
    assert editor.get("/api/documents").json() == []


def test_a_file_cannot_pretend_to_be_a_website(editor):
    response = editor.post(
        "/api/documents", params={"name": "a.website"}, content=b"x"
    )
    assert response.status_code == 400
    assert "WEBSITE" not in response.json()["detail"]


def test_without_an_address_in_the_profile(sign_in, two_companies):
    client = sign_in(Role.COMPANY_ADMIN, two_companies[0])
    response = client.post(URL)
    assert response.status_code == 409
    assert "business profile" in response.json()["detail"]


@pytest.mark.parametrize("role", [*Role, None])
def test_who_may_read_a_website(editor, sign_in, two_companies, role):
    allowed = role in {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}
    response = sign_in(role, two_companies[0]).post(URL)
    assert response.status_code == (202 if allowed else 403)


def test_companies_have_separate_websites(editor, sign_in, two_companies):
    mine = editor.post(URL).json()
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.post(URL).status_code == 409  # not the address of the first company
    set_website(other, "bakery.example")
    theirs = other.post(URL).json()
    assert theirs["id"] != mine["id"]
    assert editor.get("/api/documents").json() == [mine]
    assert other.delete(f"/api/documents/{mine['id']}").status_code == 404


# The worker with the database


@pytest.fixture
def waiting_website(test_engine, monkeypatch):
    monkeypatch.setattr(worker, "engine", test_engine)
    monkeypatch.setattr(
        worker, "embed_in_separate_program", lambda texts: [b"1234"] * len(texts)
    )
    # In this program instead of a separate one, so that it uses the test server.
    monkeypatch.setattr(worker, "read_website", read_here)
    with CompanySession(test_engine, expire_on_commit=False) as db:
        user = User(email="s@example.com", full_name="S", password_hash="x")
        company = Company(name="First")
        db.add_all([user, company])
        db.commit()
        db.enter_company(company.id)
        document = Document(
            name="bakery.example",
            kind=DocumentKind.WEBSITE,
            size=0,
            url=HOME,
            uploaded_by_id=user.id,
        )
        db.add(document)
        db.commit()
    yield document
    with test_engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(delete(table))


def read_here(url, max_pages=website.MAX_PAGES, articles=False):
    try:
        return {"sections": website.read(url, max_pages, articles)}
    except website.UnreadableWebsite as error:
        return {"error": str(error)}


def read_again(test_engine):
    with test_engine.begin() as connection:
        connection.execute(Document.__table__.update().values(status="waiting"))
    worker.do_waiting_work()
    with test_engine.connect() as connection:
        document = connection.execute(select(Document.status, Document.error)).one()
        sections = connection.execute(
            select(
                DocumentSection.location, DocumentSection.text, DocumentSection.is_used
            ).order_by(DocumentSection.position)
        ).all()
    return document, sections


def test_the_worker_reads_a_website_and_reads_it_again(
    site, test_engine, waiting_website
):
    site["bakery.example/"] = page("Fresh bread", "/a", "/b")
    site["bakery.example/a"] = page("Wrong prices", title="A")
    site["bakery.example/b"] = page("Old news", title="B")
    document, sections = read_again(test_engine)
    assert document == (DocumentStatus.READY, None)
    assert [section.location for section in sections] == [
        f"{HOME}{path}" for path in ("", "a", "b")
    ]
    assert all(section.is_used for section in sections)

    # A section that was switched off stays off, as long as its text is the same.
    with test_engine.begin() as connection:
        connection.execute(
            DocumentSection.__table__.update()
            .where(DocumentSection.position > 1)
            .values(is_used=False)
        )
    site["bakery.example/b"] = page("New news", title="B")
    _, sections = read_again(test_engine)
    assert [section.is_used for section in sections] == [True, False, True]

    # The old text stays when the website has a problem.
    site["bakery.example/"] = (500, {}, "")
    document, after = read_again(test_engine)
    assert document.status is DocumentStatus.READY
    assert "older text" in document.error and "error 500" in document.error
    assert after == sections

    site["bakery.example/"] = page("Fresh bread")
    document, sections = read_again(test_engine)
    assert document == (DocumentStatus.READY, None)
    assert len(sections) == 1


def test_a_website_that_never_worked(site, test_engine, waiting_website):
    document, sections = read_again(test_engine)
    assert document == (DocumentStatus.FAILED, "This website answered with error 404.")
    assert sections == []
