"""What each platform accepts. The numbers were checked on 2026-12-31.

- LinkedIn: 3,000 characters, from the page about the older UGC Post API.
- Instagram: 2,200 characters, 30 hashtags, 20 mentions; pictures only as JPEG
  of at most 8 MB, from the page "IG User Media".
- X: 280, counted as on the page "Counting characters", for accounts without Premium.
- YouTube: title 100 characters, description 5,000 bytes, neither with < or >,
  from the page about "videos" in the YouTube Data API.
- Pinterest: title 100 and description 800 characters, from "Create Pin".
- Facebook: 5,000 characters, which is the limit of Buffer. Meta names no limit.
- Facebook and Instagram are counted like Buffer does: an emoji is 2 or more, and
  on Instagram every new line is 2. From its page "Character limits".

Check them again before the first real post on a platform.
"""

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.models import ContentText, Media, MediaKind, Platform

NAMES = {
    Platform.LINKEDIN: "LinkedIn",
    Platform.INSTAGRAM: "Instagram",
    Platform.FACEBOOK: "Facebook",
    Platform.X: "X (Twitter)",
    Platform.YOUTUBE: "YouTube",
    Platform.PINTEREST: "Pinterest",
}
PICTURES = frozenset({MediaKind.JPG, MediaKind.PNG})
VIDEO = frozenset({MediaKind.MP4})

_LINK = re.compile(r"https?://\S+")
_MENTION = re.compile(r"(?<![\w@])@\w")
# Pictures that consist of several characters, such as flags and families.
_FLAG = re.compile("[\U0001f1e6-\U0001f1ff]{2}")
_EMOJI_PART = re.compile(
    "[\ufe0f\U0001f3fb-\U0001f3ff]|\u200d[\u2600-\u27bf\U0001f300-\U0001faff]"
)


def _bytes(text: str) -> int:
    return len(text.encode())


def facebook_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def instagram_length(text: str) -> int:
    return facebook_length(text) + text.count("\n")


def x_length(text: str) -> int:
    """How X counts: every link is 23, and emojis and Chinese characters are 2.

    X also shortens links without https://. Those are counted as normal text here.
    """
    text = _LINK.sub("x" * 23, unicodedata.normalize("NFC", text))
    text = _EMOJI_PART.sub("", _FLAG.sub("\U0001f600", text))
    return sum(1 if _is_light(ord(character)) else 2 for character in text)


def _is_light(code: int) -> bool:
    return (
        code <= 4351
        or 8192 <= code <= 8205
        or 8208 <= code <= 8223
        or 8242 <= code <= 8247
    )


@dataclass(frozen=True)
class Rules:
    """The main text is posted together with the call to action and the hashtags."""

    main: str  # "caption" or "description"
    limit: int
    count: Callable[[str], int] = len
    unit: str = "characters"
    title_limit: int | None = None  # None: this platform has no title
    max_hashtags: int | None = None
    max_mentions: int | None = None
    forbidden: str = ""
    media: frozenset[MediaKind] = PICTURES | VIDEO
    needs_media: bool = False
    max_picture_bytes: int | None = None

    @property
    def fields(self) -> tuple[str, ...]:
        """The parts of ContentText that this platform uses."""
        prompts = []
        if self.media & PICTURES:
            prompts.append("image_prompt")
        if self.media & VIDEO:
            prompts.append("video_prompt")
        title = ["title"] if self.title_limit else []
        return (*title, self.main, "call_to_action", "hashtags", *prompts)


RULES = {
    Platform.LINKEDIN: Rules("caption", 3000),
    Platform.INSTAGRAM: Rules(
        "caption",
        2200,
        count=instagram_length,
        max_hashtags=30,
        max_mentions=20,
        media=frozenset({MediaKind.JPG, MediaKind.MP4}),
        needs_media=True,
        max_picture_bytes=8_000_000,
    ),
    Platform.FACEBOOK: Rules("caption", 5000, count=facebook_length),
    Platform.X: Rules(
        "caption",
        280,
        count=x_length,
        unit="characters, where a link counts as 23 and an emoji as 2",
    ),
    Platform.YOUTUBE: Rules(
        "description",
        5000,
        count=_bytes,
        unit="bytes",
        title_limit=100,
        forbidden="<>",
        media=VIDEO,
        needs_media=True,
    ),
    Platform.PINTEREST: Rules("description", 800, title_limit=100, needs_media=True),
}


def clean_hashtags(hashtags: list[str]) -> list[str]:
    """Without "#", spaces, and repeated ones. Letters of all languages stay."""
    names = {}
    for hashtag in hashtags:
        if name := re.sub(r"[\s#]", "", hashtag):
            names.setdefault(name.casefold(), name)
    return list(names.values())


def posted_text(platform: Platform, content: ContentText) -> str:
    """The main text as it will be posted, with call to action and hashtags."""
    hashtags = " ".join(f"#{name}" for name in content.hashtags or [])
    main = getattr(content, RULES[platform].main)
    parts = [(part or "").strip() for part in (main, content.call_to_action, hashtags)]
    return "\n\n".join(part for part in parts if part)


def text_problems(platform: Platform, content: ContentText) -> list[str]:
    """Why this text cannot be posted as it is, in words for the user."""
    rules = RULES[platform]
    text, title = posted_text(platform, content), (content.title or "").strip()
    problems = []
    if not (getattr(content, rules.main) or "").strip():
        problems.append(f"The {rules.main} is missing.")
    if (length := rules.count(text)) > rules.limit:
        problems.append(
            f"The text is too long: {length:,} of {rules.limit:,}, with the call to"
            " action and hashtags."
        )
    if rules.title_limit:
        if not title:
            problems.append("The title is missing.")
        elif len(title) > rules.title_limit:
            problems.append(
                f"The title is too long: {len(title)} of {rules.title_limit}."
            )
    # Hashtags can also be written inside the text.
    if rules.max_hashtags and (found := text.count("#")) > rules.max_hashtags:
        problems.append(f"Too many hashtags: {found} of {rules.max_hashtags}.")
    if rules.max_mentions:
        found = len(_MENTION.findall(text))
        if found > rules.max_mentions:
            problems.append(f"Too many mentions: {found} of {rules.max_mentions}.")
    if any(sign in text + title for sign in rules.forbidden):
        problems.append(f"These signs are not allowed: {' '.join(rules.forbidden)}")
    return problems


def is_letter(sign: str) -> bool:
    """Also the vowel signs of Hindi, which Python's \\w leaves out."""
    return unicodedata.category(sign)[0] in "LMN" if sign else False


def banned_words_in(
    platform: Platform, content: ContentText, words: Iterable[str]
) -> list[str]:
    """Which words of the brand guidelines should not be there, as whole words."""
    text = f"{content.title or ''}\n{posted_text(platform, content)}".casefold()
    problems = []
    for word in words:
        for match in re.finditer(re.escape(word.casefold()), text):
            before, after = text[: match.start()][-1:], text[match.end() :][:1]
            if not is_letter(before) and not is_letter(after):
                problems.append(f"“{word}” is a banned word in the brand guidelines.")
                break
    return problems


def media_problems(platform: Platform, files: Iterable[Media]) -> list[str]:
    """Why these pictures and videos cannot be posted, in words for the user."""
    rules, files = RULES[platform], list(files)
    if not files:
        if not rules.needs_media:
            return []
        kinds = "video" if rules.media == VIDEO else "picture or video"
        return [f"A {kinds} is missing."]
    problems = []
    for file in files:
        if file.kind not in rules.media:
            allowed = ", ".join(kind.upper() for kind in MediaKind if kind in rules.media)
            problems.append(f"{file.name}: only {allowed} is possible here.")
        elif (
            rules.max_picture_bytes
            and file.kind in PICTURES
            and file.size > rules.max_picture_bytes
        ):
            megabytes = rules.max_picture_bytes // 1_000_000
            problems.append(f"{file.name}: at most {megabytes} MB is possible here.")
    return problems
