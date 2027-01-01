"""What each platform accepts."""

import pytest

from app.models import Content, Media, MediaKind, Platform
from app.platforms import (
    RULES,
    banned_words_in,
    facebook_length,
    instagram_length,
    media_problems,
    posted_text,
    text_problems,
    x_length,
)

P = Platform
# The approved parts and official limits, written out separately on purpose.
CAPTION = {"caption", "call_to_action", "hashtags"}
DESCRIPTION = {"title", "description", "call_to_action", "hashtags"}
PROMPTS = {"image_prompt", "video_prompt"}
FIELDS = {
    P.LINKEDIN: CAPTION | PROMPTS,
    P.INSTAGRAM: CAPTION | PROMPTS,
    P.FACEBOOK: CAPTION | PROMPTS,
    P.X: CAPTION | PROMPTS,
    P.YOUTUBE: DESCRIPTION | {"video_prompt"},
    P.PINTEREST: DESCRIPTION | PROMPTS,
}
LIMITS = {
    P.LINKEDIN: 3000,
    P.INSTAGRAM: 2200,
    P.FACEBOOK: 5000,
    P.X: 280,
    P.YOUTUBE: 5000,
    P.PINTEREST: 800,
}


def content(platform, text="Text", **values):
    """Content that is fine, except for what the test changes."""
    if RULES[platform].title_limit:
        values = {"title": "Title"} | values
    return Content(**{RULES[platform].main: text}, **values)


def file(kind, size=1000):
    return Media(name=f"bread.{kind}", kind=kind, size=size)


@pytest.mark.parametrize("platform", P)
def test_the_parts_and_the_limit_of_each_platform(platform):
    assert set(RULES[platform].fields) == FIELDS[platform]
    limit = LIMITS[platform]
    assert text_problems(platform, content(platform, "a" * limit)) == []
    [problem] = text_problems(platform, content(platform, "a" * (limit + 1)))
    assert f"{limit + 1:,} of {limit:,}" in problem


def test_call_to_action_and_hashtags_count_too():
    text = content(P.X, "a" * 260, call_to_action="Order now", hashtags=["bread"])
    assert posted_text(P.X, text) == "a" * 260 + "\n\nOrder now\n\n#bread"
    assert text_problems(P.X, text) == []  # exactly 279
    text.hashtags = ["breads", "x"]
    [problem] = text_problems(P.X, text)
    assert "283 of 280" in problem


@pytest.mark.parametrize("platform", P)
@pytest.mark.parametrize("empty", [None, "", "  "])
def test_missing_text(platform, empty):
    text = content(platform, empty, hashtags=["bread"])
    assert text_problems(platform, text) == [
        f"The {RULES[platform].main} is missing."
    ]


@pytest.mark.parametrize("platform", [P.YOUTUBE, P.PINTEREST])
def test_titles(platform):
    assert text_problems(platform, content(platform, title="a" * 100)) == []
    [problem] = text_problems(platform, content(platform, title="a" * 101))
    assert "101 of 100" in problem
    [problem] = text_problems(platform, content(platform, title=" "))
    assert problem == "The title is missing."


def test_youtube_counts_bytes_and_refuses_signs():
    assert text_problems(P.YOUTUBE, content(P.YOUTUBE, "त" * 1666)) == []
    assert text_problems(P.YOUTUBE, content(P.YOUTUBE, "त" * 1667)) != []
    for values in ({"title": "Bread <3"}, {"text": "a > b"}):
        [problem] = text_problems(P.YOUTUBE, content(P.YOUTUBE, **values))
        assert "not allowed" in problem


def test_instagram_hashtags_and_mentions():
    # Also counts the hashtags that are inside the text.
    text = content(P.INSTAGRAM, "#one", hashtags=[f"tag{n}" for n in range(29)])
    assert text_problems(P.INSTAGRAM, text) == []
    text.hashtags = [f"tag{n}" for n in range(30)]
    assert text_problems(P.INSTAGRAM, text) == ["Too many hashtags: 31 of 30."]
    assert text_problems(P.INSTAGRAM, content(P.INSTAGRAM, "@anna " * 20)) == []
    problems = text_problems(P.INSTAGRAM, content(P.INSTAGRAM, "@anna " * 21))
    assert problems == ["Too many mentions: 21 of 20."]
    assert text_problems(P.INSTAGRAM, content(P.INSTAGRAM, "me@x.example " * 21)) == []


@pytest.mark.parametrize(
    ("text", "length"),
    [
        ("Hello, world! 👋", 16),  # the example in the documentation of X
        ("Read https://example.com/" + "a" * 200, 28),
        ("ताज़ा रोटी", 10),
        ("क्‍ष", 4),  # the invisible joiner is part of Hindi here
        ("面包", 4),
        ("👨‍👩‍👧", 2),
        ("👍🏽", 2),
        ("🇮🇳🇮🇳", 4),
        ("❤️", 2),
    ],
)
def test_how_x_counts(text, length):
    assert x_length(text) == length


@pytest.mark.parametrize(
    ("platform", "kinds"),
    [
        (P.LINKEDIN, "jpg png mp4 none"),
        (P.INSTAGRAM, "jpg mp4"),
        (P.FACEBOOK, "jpg png mp4 none"),
        (P.X, "jpg png mp4 none"),
        (P.YOUTUBE, "mp4"),
        (P.PINTEREST, "jpg png mp4"),
    ],
)
def test_which_files_are_possible(platform, kinds):
    for kind in MediaKind:
        assert (media_problems(platform, [file(kind)]) == []) == (kind in kinds), kind
    assert (media_problems(platform, []) == []) == ("none" in kinds)


def test_media_problems_are_clear():
    files = [file(MediaKind.PNG), file(MediaKind.JPG, 8_000_001)]
    assert media_problems(P.INSTAGRAM, files) == [
        "bread.png: only JPG, MP4 is possible here.",
        "bread.jpg: at most 8 MB is possible here.",
    ]
    assert media_problems(P.INSTAGRAM, [file(MediaKind.MP4, 90_000_000)]) == []
    assert media_problems(P.YOUTUBE, []) == ["A video is missing."]
    assert media_problems(P.PINTEREST, []) == ["A picture or video is missing."]


def test_banned_words_only_as_whole_words():
    text = content(
        P.YOUTUBE, "Not cheaper. कमाल", title="CHEAP bread", hashtags=["sale"]
    )
    found = banned_words_in(P.YOUTUBE, text, ["cheap", "sale", "eaper", "कम", "free"])
    assert [problem.split("”")[0] for problem in found] == ["“cheap", "“sale"]
    text.title = "Bread"
    assert banned_words_in(P.YOUTUBE, text, ["cheap", "कम"]) == []
    assert len(banned_words_in(P.YOUTUBE, content(P.YOUTUBE, "a कम b"), ["कम"])) == 1


def test_buffer_counts_more_than_letters():
    assert facebook_length("a😀\n") == 4
    assert instagram_length("a😀\n") == 5
