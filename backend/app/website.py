"""Reads the pages of one website, in short sections with their address.

The worker runs this file as a separate program, like extraction.py:

    python -m app.website <address> <number of pages> [articles]

The address comes from a user, and links and redirects come from strangers. So
every connection goes through _connect(), which only opens public internet
addresses: never this PC, the router or another device in the network.
"""

import http.client
import ipaddress
import json
import logging
import re
import socket
import ssl
import sys
import time
import zlib
from collections import deque
from collections.abc import Iterator
from typing import NamedTuple
from urllib.parse import quote, urljoin, urlsplit

from app.extraction import MAX_TEXT, Part, split

MAX_PAGES = 20
MAX_REQUESTS = 40  # pages that turn out to be errors or pictures count here
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_ADDRESS = 500  # characters; what the database can keep
MAX_REDIRECTS = 5
SECONDS_IN_TOTAL = 150  # then we use what we have
SECONDS_PER_PAGE = 20
SECONDS_WITHOUT_ANSWER = 10
SECONDS_BETWEEN_REQUESTS = 1.0  # polite to small websites
BOT = "MarketMindBot"
PORTS = {"http": 80, "https": 443}

# Addresses that are public in name only: they lead to IPv4 addresses that are
# written inside them, or are reserved.
_NOT_REALLY_PUBLIC = [
    ipaddress.ip_network(network)
    for network in ("192.0.0.0/24", "192.88.99.0/24", "2001::/23", "2002::/16")
]
_PUBLIC_IPV6 = ipaddress.ip_network("2000::/3")
_TRACKING = re.compile(r"utm_|gclid$|fbclid$|msclkid$", re.IGNORECASE)
_NOT_A_PAGE = re.compile(
    r"\.(7z|avi|bmp|css|csv|docx?|epub|exe|gif|gz|ico|jpe?g|js|json|mov|mp[34]|ods|odt"
    r"|pdf|png|pptx?|rar|rss|svg|tar|tiff?|txt|wav|webm|webp|woff2?|xlsx?|xml|zip)$",
    re.IGNORECASE,
)
# Addresses of blog posts and news, such as /blog/diwali or /2027/01/new-shop.
ARTICLE = re.compile(
    r"/(blogs?|news|articles?|stories|posts?|insights|journal|guides?|recipes?"
    r"|events?|offers?|campaigns?)(/|$)|/20\d\d/\d\d?/",
    re.IGNORECASE,
)


class UnreadableWebsite(Exception):
    """The message is shown to the user."""


class Skipped(UnreadableWebsite):
    """This page cannot be used. For the first page, the user sees the message."""


class Answer(NamedTuple):
    url: str  # after redirects
    status: int
    content_type: str
    body: bytes


# Safe connections


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and ip not in _PUBLIC_IPV6:
        return False
    return (
        ip.is_global
        and not ip.is_multicast
        and not any(ip in network for network in _NOT_REALLY_PUBLIC)
    )


def _public_addresses(host: str, port: int) -> list[str]:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise Skipped(
            "This website was not found. Check the address in your business profile."
        ) from None
    addresses = [entry[4][0] for entry in found]
    if not addresses or not all(_is_public(address) for address in addresses):
        raise Skipped("This address is not a public website, so it is not opened.")
    return list(dict.fromkeys(addresses))


def _connect(host: str, port: int) -> socket.socket:
    """Connects to the address that was checked, and does not look it up again."""
    problem = None
    for address in _public_addresses(host, port)[:4]:
        try:
            return socket.create_connection((address, port), SECONDS_WITHOUT_ANSWER)
        except OSError as error:
            problem = error
    raise problem


def _tls() -> ssl.SSLContext:
    import certifi

    context = ssl.create_default_context()
    # Windows only downloads some of its certificates when a browser needs them.
    context.load_verify_locations(certifi.where())
    return context


def _request(url: str) -> tuple[Answer, str | None]:
    """One request, without following redirects. Returns where it redirects to."""
    parts = urlsplit(url)
    ends = time.monotonic() + SECONDS_PER_PAGE
    connection = http.client.HTTPConnection(parts.hostname)
    connection.auto_open = 0  # it must never connect by itself
    try:
        connection.sock = _connect(parts.hostname, PORTS[parts.scheme])
        if parts.scheme == "https":
            connection.sock = _tls().wrap_socket(
                connection.sock, server_hostname=parts.hostname
            )
        connection.request(
            "GET",
            parts.path + (f"?{parts.query}" if parts.query else ""),
            headers={
                "Host": parts.netloc,
                "User-Agent": f"{BOT}/1.0",
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.5",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        response = connection.getresponse()
        body = bytearray()
        while len(body) < MAX_PAGE_BYTES and (piece := response.read1(65536)):
            body += piece
            if time.monotonic() > ends:
                raise TimeoutError
    except ssl.SSLCertVerificationError:
        raise Skipped("The security certificate of this website is not valid.") from None
    except (OSError, http.client.HTTPException):
        raise Skipped(
            "This website could not be reached. Check the address in your business"
            " profile, or try again later."
        ) from None
    finally:
        connection.close()
    body = bytes(body[:MAX_PAGE_BYTES])
    encoding = response.getheader("Content-Encoding", "identity").lower()
    if encoding == "gzip":  # some servers do this without being asked
        try:
            body = zlib.decompressobj(31).decompress(body, MAX_PAGE_BYTES)
        except zlib.error:
            body = b""
    elif encoding != "identity":
        body = b""
    content_type = response.getheader("Content-Type", "").lower()
    target = response.getheader("Location") if 300 <= response.status < 400 else None
    return Answer(url, response.status, content_type, body), target


# Addresses


def clean_address(url: str, base: str = "") -> str | None:
    """One way of writing each address. None if it is not a normal web page."""
    try:
        parts = urlsplit(urljoin(base, url.strip()))
        port = parts.port
        host = (parts.hostname or "").encode("idna").decode().lower()
    except (ValueError, UnicodeError):
        return None
    if parts.scheme not in PORTS or not host or parts.username is not None:
        return None
    if port not in (None, PORTS[parts.scheme]):
        return None
    if ":" in host:
        host = f"[{host}]"
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~")
    query = "&".join(
        item
        for item in parts.query.split("&")
        if not _TRACKING.match(item.partition("=")[0])
    )
    query = quote(query, safe="/%:@!$&'()*+,;=~?")
    url = f"{parts.scheme}://{host}{path}" + (f"?{query}" if query else "")
    return url if len(url) <= MAX_ADDRESS else None


def site_of(url: str) -> str:
    """www.example.com and example.com are the same site."""
    return (urlsplit(url).hostname or "").removeprefix("www.")


def _same_page(url: str) -> tuple[str, str, str]:
    parts = urlsplit(url)
    return site_of(url), parts.path.rstrip("/"), parts.query


# robots.txt: what the owner of the website allows (RFC 9309)


class Rules(NamedTuple):
    rules: list[tuple[str, bool]]  # path pattern, allowed
    delay: float

    def allow(self, url: str) -> bool:
        """The longest pattern that fits decides. With two equal ones: allowed."""
        parts = urlsplit(url)
        path = _escaped(parts.path + (f"?{parts.query}" if parts.query else ""))
        fitting = [
            (len(pattern), allowed)
            for pattern, allowed in self.rules
            if _fits(pattern, path)
        ]
        return max(fitting)[1] if fitting else True


def _escaped(path: str) -> str:
    path = quote(path, safe="/%:@!$&'()*+,;=~?")
    return re.sub("%[0-9a-fA-F]{2}", lambda match: match[0].upper(), path)


def _fits(pattern: str, path: str) -> bool:
    """* is any text, and $ at the end means that the path must end there."""
    first, *others = pattern.removesuffix("$").split("*")
    if not path.startswith(first):
        return False
    if not pattern.endswith("$"):
        others.append("")
    elif not others:
        return path == first
    position = len(first)
    for part in others[:-1]:
        position = path.find(part, position)
        if position < 0:
            return False
        position += len(part)
    return path.endswith(others[-1]) and len(path) - len(others[-1]) >= position


def read_rules(text: str) -> Rules:
    groups: dict[str, list[tuple[str, str]]] = {}
    names: list[str] = []
    in_rules = False
    for line in text.removeprefix("\ufeff").splitlines():
        key, colon, value = line.partition("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon:
            continue
        if key == "user-agent":
            if in_rules:
                names, in_rules = [], False
            names.append(re.split(r"[/\s]", value.lower())[0])
            groups.setdefault(names[-1], [])
        elif key in ("allow", "disallow", "crawl-delay"):
            in_rules = True
            for name in names:
                groups[name].append((key, value))
    ours = groups.get(BOT.lower(), groups.get("*", []))
    delay = SECONDS_BETWEEN_REQUESTS
    for key, value in ours:
        if key == "crawl-delay" and re.fullmatch(r"\d{1,6}(\.\d{1,6})?", value):
            delay = max(delay, float(value))
    return Rules(
        [
            (_escaped(value), key == "allow")
            for key, value in ours
            if key != "crawl-delay" and value
        ],
        delay,
    )


# Reading


class Reader:
    def __init__(self, start: str):
        self.site = site_of(start)
        self.ends = time.monotonic() + SECONDS_IN_TOTAL
        self.next_request = 0.0
        self.rules: dict[str, Rules] = {}

    def _wait(self, delay: float) -> None:
        """Keeps the pause between requests, unless there is no time for it."""
        now = time.monotonic()
        if max(now, self.next_request) >= self.ends:
            raise OutOfTime
        time.sleep(max(0, self.next_request - now))
        self.next_request = time.monotonic() + delay

    def _rules_for(self, url: str) -> Rules:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self.rules:
            address, rules = f"{origin}/robots.txt", Rules([], SECONDS_BETWEEN_REQUESTS)
            for _ in range(MAX_REDIRECTS + 1):
                self._wait(SECONDS_BETWEEN_REQUESTS)
                answer, target = _request(address)
                if target is None or not (address := clean_address(target, address)):
                    break
            if answer.status >= 500 or answer.status == 429:
                # The owner may have rules that we cannot see right now.
                raise Skipped(
                    "This website has a problem at the moment. Please try again later."
                )
            if answer.status == 200:
                rules = read_rules(answer.body.decode("utf-8", "replace"))
            self.rules[origin] = rules
        return self.rules[origin]

    def get(self, url: str) -> Answer:
        """Follows redirects, but only within the website."""
        for _ in range(MAX_REDIRECTS + 1):
            rules = self._rules_for(url)
            if not rules.allow(url):
                raise Skipped(
                    "The owner of this website does not allow programs to read it"
                    " (robots.txt)."
                )
            self._wait(rules.delay)
            answer, target = _request(url)
            if target is None:
                break
            url = clean_address(target, url)
            if url is None:
                raise Skipped("This website leads to an address that cannot be opened.")
            if site_of(url) != self.site:
                raise Skipped(
                    f"This address leads to another website ({site_of(url)[:100]})."
                    " If that is yours, enter it in your business profile."
                )
        else:
            raise Skipped("This website redirects too many times.")
        if answer.status in (401, 403, 429):
            raise Skipped("This website does not let programs read it.")
        if answer.status != 200:
            raise Skipped(f"This website answered with error {answer.status}.")
        if not answer.content_type.startswith(("text/html", "application/xhtml+xml")):
            raise Skipped("There is no web page at this address.")
        return answer


class OutOfTime(Exception):
    pass


def _decode(answer: Answer) -> str:
    """The server or the page itself says which kind of text it is."""
    pattern = r"charset\s*=\s*[\"']?\s*([\w.:-]+)"
    names = re.findall(pattern, answer.content_type)[:1]
    names += re.findall(pattern, answer.body[:2048].decode("latin-1"), re.I)[:1]
    # A page that was cut off may end in half a character.
    errors = "ignore" if len(answer.body) == MAX_PAGE_BYTES else "strict"
    for name in [*names, "utf-8"]:
        try:
            return answer.body.decode(name, errors)
        except (LookupError, ValueError):
            pass
    return answer.body.decode("cp1252", "replace")


def _read_page(answer: Answer) -> tuple[Part, list[str]]:
    """The text without menus and advertising, and the links to other pages."""
    import trafilatura
    from lxml import etree, html

    text = re.sub(r"^\s*<\?xml[^>]*>", "", _decode(answer).replace("\0", ""))
    try:
        tree = html.document_fromstring(text)
    except (etree.LxmlError, ValueError):
        return Part(answer.url, ""), []
    bases = tree.xpath("//base/@href")
    base = urljoin(answer.url, bases[0]) if bases else answer.url
    links = [
        link for href in tree.xpath("//a/@href") if (link := clean_address(href, base))
    ]
    # Menus, and messages such as "Please switch on JavaScript".
    for element in tree.xpath("//nav | //noscript | //script | //style"):
        element.drop_tree()
    title = tree.findtext(".//title") or ""
    text = trafilatura.extract(
        tree, include_comments=False, include_tables=True, favor_recall=True
    )
    return Part(answer.url, text or "", " ".join(title.split())), links


def read_pages(start: str, max_pages: int, articles: bool = False) -> Iterator[Part]:
    """The first page, then the pages that it links to, and so on.

    With articles, every second page is a blog post or news, if there are any.
    """
    url = clean_address(start)
    if url is None:
        raise UnreadableWebsite("This web address cannot be opened.")
    reader = Reader(url)
    waiting, seen, pages, requests = deque([url]), {_same_page(url)}, 0, 0
    preferred = deque()
    while (waiting or preferred) and pages < max_pages and requests < MAX_REQUESTS:
        is_their_turn = preferred and (pages % 2 or not waiting)
        url = (preferred if is_their_turn else waiting).popleft()
        requests += 1
        try:
            answer = reader.get(url)
        except Skipped:
            if requests == 1:
                raise
            continue
        except OutOfTime:
            if requests == 1:
                raise UnreadableWebsite("This website is too slow to read.") from None
            return
        final = _same_page(answer.url)
        if final != _same_page(url) and final in seen:
            continue  # it redirects to a page that we have, or will read
        seen.add(final)
        part, links = _read_page(answer)
        pages += 1
        yield part
        # Addresses with a "?" are often the same page in another order.
        for link in sorted(links, key=lambda link: "?" in link):
            if (
                site_of(link) == reader.site
                and _same_page(link) not in seen
                and not _NOT_A_PAGE.search(urlsplit(link).path)
            ):
                seen.add(_same_page(link))
                is_article = articles and ARTICLE.search(urlsplit(link).path)
                (preferred if is_article else waiting).append(link)


def read(
    start: str, max_pages: int = MAX_PAGES, articles: bool = False
) -> list[dict]:
    sections, texts, length = [], set(), 0
    for part in read_pages(start, max_pages, articles):
        length += len(part.text)
        if length > MAX_TEXT:
            break
        for section in split(part):
            if section["text"] not in texts:  # the same page under two addresses
                texts.add(section["text"])
                sections.append(section)
    if not sections:
        raise UnreadableWebsite(
            "No text was found on this website. Websites that are built only with"
            " JavaScript cannot be read."
        )
    return sections


def main() -> None:
    logging.disable()  # libraries may quote the website
    try:
        answer = {"sections": read(sys.argv[1], int(sys.argv[2]), "articles" in sys.argv[3:])}
    except UnreadableWebsite as error:
        answer = {"error": str(error)}
    except Exception as error:
        print(f"{type(error).__name__}", file=sys.stderr)
        answer = {"error": "This website could not be read."}
    print(json.dumps(answer))


if __name__ == "__main__":
    main()
