"""The content API: platforms, editing, writing again, files and removing."""

import threading

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import claims, media, storage
from app.auth import Account
from app.contents import choose_media
from app.models import (
    AuditLog,
    Base,
    BrandGuidelines,
    Company,
    Content,
    ContentMedia,
    ContentRewrite,
    ContentStatus,
    Media,
    Platform,
    Role,
    TopicStatus,
    User,
)
from app.tenancy import CompanySession
from tests.test_documents import stored_files
from tests.test_topics import new_strategy, new_topic

# Fixtures: a Social Media Manager, and topics that the AI has written.
from tests.test_topics_api import (  # noqa: F401
    FEBRUARY,
    MONTH,
    act,
    edit,
    editor,
    fixed_day,
    written,
)

S = ContentStatus
JPG = b"\xff\xd8\xff\xe0 picture"
PNG = b"\x89PNG\r\n\x1a\n picture"
MP4 = b"\0\0\0\x18ftypmp42\0\0\0\0mp42isom video"
TEXTS = ("caption", "title", "description", "hashtags", "call_to_action")
TEXTS += ("image_prompt", "video_prompt")


@pytest.fixture
def topic(written):
    return written(TopicStatus.APPROVED)


def choose(client, topic, *platforms):
    body = {"version": topic["version"], "platforms": platforms}
    return client.post(f"/api/topics/{topic['id']}/contents", json=body)


@pytest.fixture
def draft(editor, topic, db):
    """Returns a function that chooses a platform, and writes like the worker."""

    def create(platform="linkedin", topic=topic, **values):
        content = next(
            c for c in choose(editor, topic, platform).json() if c["platform"] == platform
        )
        main = "description" if platform in ("youtube", "pinterest") else "caption"
        values = {main: "Text", "is_sample": True, "status": S.DRAFT} | values
        db.execute(update(Content).where(Content.id == content["id"]).values(**values))
        db.commit()
        db.expire_all()
        return get(editor, content)

    return create


def get(client, content):
    return client.get(f"/api/contents/{content['id']}").json()


def change(client, content, **changes):
    body = {name: content[name] for name in (*TEXTS, "version")} | changes
    return client.put(f"/api/contents/{content['id']}", json=body)


def rewrite(client, content, comment=None):
    body = {"version": content["version"], "comment": comment}
    return client.post(f"/api/contents/{content['id']}/rewrite", json=body)


def use(client, content, *files):
    body = {"version": content["version"], "media_ids": [file["id"] for file in files]}
    return client.put(f"/api/contents/{content['id']}/media", json=body)


def send(client, content):
    body = {"version": content["version"]}
    return client.post(f"/api/contents/{content['id']}/submit", json=body)


def judge(client, contents, action, comment=None):
    chosen = [{k: c[k] for k in ("id", "version", "topic_version")} for c in contents]
    body = {"contents": chosen, "action": action, "comment": comment}
    return client.post("/api/contents/decision", json=body)


def remove(client, content):
    url = f"/api/contents/{content['id']}"
    return client.delete(url, params={"version": content["version"]})


def upload(client, topic, name="bread.jpg", content=JPG):
    url = f"/api/topics/{topic['id']}/media"
    return client.post(url, params={"name": name}, content=content)


# Platforms


def test_what_each_platform_uses(editor):
    found = {one["platform"]: one for one in editor.get("/api/platforms").json()}
    assert len(found) == 6
    assert (found["x"]["limit"], found["x"]["title_limit"]) == (280, None)
    assert "description" in found["youtube"]["fields"]
    assert found["youtube"]["media"] == ["mp4"] and found["youtube"]["needs_media"]
    assert found["instagram"]["media"] == ["jpg", "mp4"]


def test_choosing_platforms(editor, topic):
    response = choose(editor, topic, "x", "linkedin", "x")
    assert response.status_code == 202
    first = response.json()
    assert [(c["platform"], c["status"]) for c in first] == [
        ("linkedin", "waiting"),
        ("x", "waiting"),
    ]
    assert first[0]["topic_title"] == topic["title"]
    assert not first[0]["from_older_topic"]
    assert first[0]["problems"] == []  # there is nothing to check yet
    more = choose(editor, topic, "x", "youtube").json()
    assert [c["platform"] for c in more] == ["linkedin", "x", "youtube"]
    assert more[:2] == first
    assert editor.get(f"/api/topics/{topic['id']}/contents").json() == more
    assert choose(editor, topic).status_code == 422
    assert choose(editor, topic, "myspace").status_code == 422


def test_only_approved_topics_as_on_the_screen(editor, written, topic):
    refused = choose(editor, written(), "x")
    assert refused.status_code == 409
    assert "Approve the topic first" in refused.json()["detail"]
    assert choose(editor, topic | {"version": 9}, "x").status_code == 409
    assert choose(editor, topic | {"id": 0}, "x").status_code == 404


def test_the_overview(editor, draft, written):
    later = written(TopicStatus.APPROVED, day=20)
    second, first = draft("x", topic=later), draft("linkedin")
    found = editor.get("/api/contents", params=MONTH).json()
    assert [c["id"] for c in found] == [first["id"], second["id"]]
    day = {"start": "2027-02-20", "end": "2027-02-20"}
    assert len(editor.get("/api/contents", params=day).json()) == 1
    wide = {"start": FEBRUARY, "end": "2027-09-01"}
    assert editor.get("/api/contents", params=wide).status_code == 422


# Editing


def test_editing(editor, draft, db):
    content = draft()
    new = {"caption": " Fresh  ", "hashtags": ["#Bread", "bread", "#"], "title": "  "}
    saved = change(editor, content, **new)
    assert saved.status_code == 200
    saved = saved.json()
    assert (saved["caption"], saved["hashtags"]) == ("Fresh", ["Bread"])
    assert saved["title"] is None and saved["length"] == len("Fresh\n\n#Bread")
    assert saved["version"] == content["version"] + 1
    assert saved == get(editor, content)
    # The same text again changes nothing. An old screen is refused.
    assert change(editor, saved).json() == saved
    assert change(editor, content, caption="Old").status_code == 409
    log = db.scalars(select(AuditLog).where(AuditLog.action == "content_edited")).all()
    details = {"name": "Topic 2", "platforms": ["linkedin"]}
    assert [entry.details for entry in log] == [details]


def test_too_long_text_is_saved_with_the_problem(editor, draft):
    saved = change(editor, draft("x"), caption="a" * 281).json()
    assert saved["caption"] == "a" * 281
    assert ["too long" in problem for problem in saved["problems"]] == [True]
    fixed = change(editor, saved, caption="a" * 280).json()
    assert fixed["problems"] == []
    assert change(editor, fixed, caption="a" * 10_001).status_code == 422


def test_fields_that_a_platform_does_not_use(editor, draft):
    assert change(editor, draft(), title="Title").status_code == 422
    assert change(editor, draft("youtube"), caption="Text").status_code == 422


def test_banned_words_are_a_warning(editor, draft, db, two_companies):
    db.query(BrandGuidelines).delete()
    db.add(BrandGuidelines(company_id=two_companies[0].id, banned_words=["cheap"]))
    db.commit()
    saved = change(editor, draft(), caption="Cheap bread").json()
    assert "cheap" in saved["warnings"][0] and saved["problems"] == []


def test_an_unconfirmed_statement_is_shown_until_the_text_changes(editor, draft):
    note = claims.note(["We are certified"])
    saved = draft(error=note)
    assert saved["warnings"] == [note] and saved["error"] is None
    sent = send(editor, saved).json()  # who approves it must see it too
    assert sent["status"] == "in_review" and sent["warnings"] == [note]
    changed = change(editor, sent, caption="We bake").json()
    assert changed["warnings"] == [] and changed["error"] is None


@pytest.mark.parametrize("status", [S.WAITING, S.WRITING])
def test_nothing_changes_while_the_ai_writes(editor, draft, status):
    content = draft(status=status)
    answers = [
        change(editor, content, caption="New"),
        rewrite(editor, content, "Shorter"),
        use(editor, content),
        remove(editor, content),
    ]
    assert [answer.status_code for answer in answers] == [409] * 4
    assert get(editor, content) == content


def test_content_of_an_older_topic(editor, draft, topic):
    content = draft()
    changed = edit(editor, topic, title="New title").json()
    after = get(editor, content)
    assert after["from_older_topic"] and after["topic_title"] == "New title"
    assert rewrite(editor, after, "Update").status_code == 409  # not approved yet
    act(editor, [changed], "approved")
    assert get(editor, content)["from_older_topic"]
    assert rewrite(editor, after, "Update").status_code == 202


# Writing again


def test_writing_again_keeps_the_old_text(editor, draft):
    content = draft()
    assert rewrite(editor, content).status_code == 422
    waiting = rewrite(editor, content, "Shorter").json()
    assert (waiting["status"], waiting["caption"]) == ("waiting", "Text")
    [old] = waiting["rewrites"]
    assert (old["comment"], old["caption"]) == ("Shorter", "Text")
    assert old["user_name"].startswith("user")


def test_after_a_failure(editor, draft):
    failed = draft(status=S.FAILED, caption=None, is_sample=None, error="Too slow")
    assert failed["error"] == "Too slow"
    by_hand = change(editor, failed, caption="My text").json()
    assert (by_hand["status"], by_hand["is_sample"]) == ("draft", False)
    failed = draft("x", status=S.FAILED, caption=None, is_sample=None)
    assert rewrite(editor, failed).json()["status"] == "waiting"


# Pictures and videos


@pytest.mark.parametrize(
    ("name", "content", "kind", "content_type"),
    [
        ("a.jpg", JPG, "jpg", "image/jpeg"),
        ("a.JPEG", JPG, "jpg", "image/jpeg"),
        ("a.png", PNG, "png", "image/png"),
        ("a.mp4", MP4, "mp4", "video/mp4"),
    ],
)
def test_upload_show_and_remove(
    editor, topic, db, storage_dir, name, content, kind, content_type
):
    response = upload(editor, topic, name, content)
    assert response.status_code == 201
    saved = response.json()
    assert (saved["name"], saved["kind"]) == (name, kind)
    assert saved["size"] == len(content)
    url = f"/api/topics/{topic['id']}/media"
    assert editor.get(url).json() == [saved]
    file = editor.get(f"/api/media/{saved['id']}/file")
    assert file.content == content
    assert file.headers["content-type"] == content_type
    assert file.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in file.headers["content-security-policy"]
    part = editor.get(f"/api/media/{saved['id']}/file", headers={"Range": "bytes=0-1"})
    assert (part.status_code, part.content) == (206, content[:2])  # for videos
    assert editor.delete(f"/api/media/{saved['id']}").status_code == 204
    assert editor.get(url).json() == [] and stored_files(storage_dir) == []
    actions = db.scalars(select(AuditLog.action).order_by(AuditLog.id)).all()
    assert actions[-2:] == ["media_uploaded", "media_removed"]


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("a.gif", b"GIF89a", "type of file"),
        ("a.svg", b"<svg>", "type of file"),
        ("a.mov", MP4, "type of file"),
        ("jpeg", JPG, "type of file"),
        ("a.jpg", b"", "empty"),
        ("a.jpg", PNG, "not a valid .jpg"),
        ("a.png", b"<script>", "not a valid .png"),
        ("a.mp4", b"MZ\x90\0", "not a valid .mp4"),
        ("a.mp4", b"\0\0\0\x14ftypqt  \0\0\0\0qt   isom", "not a valid .mp4"),
        ("a.mp4", b"\0\0\0\x18ftypheic\0\0\0\0mif1heic", "not a valid .mp4"),
    ],
)
def test_files_that_are_refused(editor, topic, storage_dir, name, content, message):
    response = upload(editor, topic, name, content)
    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert stored_files(storage_dir) == []


def test_the_limits_for_files(editor, topic, storage_dir, monkeypatch):
    assert storage.MAX_PICTURE_BYTES == 10 * 1024 * 1024
    assert storage.MAX_VIDEO_BYTES == 100 * 1024 * 1024
    assert storage.MAX_COMPANY_MEDIA_BYTES == 1024 * 1024 * 1024
    monkeypatch.setattr(storage, "MAX_PICTURE_BYTES", 100)
    monkeypatch.setattr(storage, "MAX_VIDEO_BYTES", 500)
    monkeypatch.setattr(storage, "MAX_COMPANY_MEDIA_BYTES", 600)
    assert upload(editor, topic, content=JPG.ljust(101)).status_code == 413
    assert upload(editor, topic, "a.mp4", MP4.ljust(501)).status_code == 413
    assert upload(editor, topic, "a.mp4", MP4.ljust(500)).status_code == 201
    assert upload(editor, topic, content=JPG.ljust(100)).status_code == 201
    full = upload(editor, topic)
    assert full.status_code == 409 and "1 GB" in full.json()["detail"]
    assert len(stored_files(storage_dir)) == 2
    assert upload(editor, {"id": 0}).status_code == 404


def test_choosing_files_for_a_platform(editor, draft, topic, written, db):
    content = draft("instagram")
    assert content["problems"] == ["A picture or video is missing."]
    jpg = upload(editor, topic).json()
    png = upload(editor, topic, "b.png", PNG).json()
    saved = use(editor, content, png, jpg).json()
    assert saved["media_ids"] == [jpg["id"], png["id"]]
    assert saved["problems"] == ["b.png: only JPG, MP4 is possible here."]
    assert saved["version"] > content["version"]
    assert use(editor, saved, jpg, png).json() == saved  # nothing changed
    assert use(editor, content, jpg).status_code == 409  # an old screen
    # A file that is in use cannot disappear from the content unnoticed.
    refused = editor.delete(f"/api/media/{png['id']}")
    assert refused.status_code == 409 and "Take it out" in refused.json()["detail"]
    saved = use(editor, saved, jpg).json()
    assert saved["problems"] == []
    assert editor.delete(f"/api/media/{png['id']}").status_code == 204
    # Files of another topic do not belong here.
    other = upload(editor, written(TopicStatus.APPROVED, day=9)).json()
    assert use(editor, saved, jpg, other).status_code == 404
    assert use(editor, saved, png).status_code == 404
    assert get(editor, saved) == saved


# Taking a platform away


def test_removing_a_platform(editor, draft, topic, db, storage_dir):
    content, other = draft(), draft("x")
    content = use(editor, content, upload(editor, topic).json()).json()
    db.add(
        ContentRewrite(
            company_id=db.get(Content, content["id"]).company_id,
            content_id=content["id"],
            content_version=1,
            comment="x",
            is_sample=True,
            user_id=editor.user_id,
        )
    )
    db.commit()
    assert remove(editor, content | {"version": 1}).status_code == 409
    assert remove(editor, content).status_code == 204
    assert remove(editor, content).status_code == 404
    [left] = editor.get(f"/api/topics/{topic['id']}/contents").json()
    assert left | {"rewrites": [], "reviews": []} == other
    for model, left in ((ContentRewrite, 0), (ContentMedia, 0), (Media, 1)):
        assert db.scalar(select(func.count(model.id))) == left
    assert len(stored_files(storage_dir)) == 1
    entry = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).one()
    assert entry.action == "content_removed"
    assert entry.details == {"name": "Topic 2", "platforms": ["linkedin"]}
    # It can be chosen again, and starts from nothing.
    again = choose(editor, topic, "linkedin").json()[0]
    assert (again["status"], again["caption"]) == ("waiting", None)


# Approving


def test_from_a_request_for_changes_to_approval(editor, draft):
    content = draft()
    assert judge(editor, [content], "approved").status_code == 409  # not in review
    content = send(editor, content).json()
    assert (content["status"], content["is_decided"]) == ("in_review", False)
    assert send(editor, content).status_code == 409
    assert judge(editor, [content], "revision_requested", " ").status_code == 422
    [content] = judge(editor, [content], "revision_requested", "Add prices").json()
    assert content["status"] == "revision_requested"
    assert (content["requested_changes"], content["is_decided"]) == ("Add prices", True)
    assert send(editor, content).status_code == 409  # nothing was changed yet
    same = change(editor, content).json()
    assert same["version"] == content["version"]
    content = change(editor, content, caption="With prices").json()
    assert (content["status"], content["requested_changes"]) == ("draft", None)
    content = send(editor, content).json()
    [content] = judge(editor, [content], "approved", "Good").json()
    assert content["status"] == "approved"
    reviews = get(editor, content)["reviews"]
    assert [(r["action"], r["comment"]) for r in reviews] == [
        ("submitted", None),
        ("revision_requested", "Add prices"),
        ("submitted", None),
        ("approved", "Good"),
    ]
    assert all(r["user_name"] and r["created_at"] for r in reviews)
    assert remove(editor, content).status_code == 409


def test_problems_stop_it_and_banned_words_only_warn(editor, draft, topic, db):
    long = draft("x", caption="a" * 281)
    response = send(editor, long)
    assert response.status_code == 409
    assert "281 of 280" in response.json()["detail"]
    company_id = db.get(Content, long["id"]).company_id
    db.add(BrandGuidelines(company_id=company_id, banned_words=["cheap"]))
    db.commit()
    content = send(editor, draft(caption="Cheap bread")).json()
    assert content["warnings"]
    assert judge(editor, [content], "approved").status_code == 200


@pytest.mark.parametrize("action", ["approved", "rejected", "revision_requested"])
def test_the_ai_may_write_it_again(editor, draft, action):
    content = send(editor, draft()).json()
    [content] = judge(editor, [content], action, "Shorter").json()
    answer = rewrite(editor, content)
    if action == "revision_requested":  # the comment is known already
        assert answer.status_code == 202
        assert answer.json()["rewrites"][0]["comment"] == "Shorter"
    elif action == "approved":
        assert answer.status_code == 422
        assert rewrite(editor, content, "Longer").json()["status"] == "waiting"
    else:
        assert answer.status_code == 409


def test_approved_content_that_changes_is_a_draft(editor, draft, topic):
    content = send(editor, draft()).json()
    [content] = judge(editor, [content], "approved").json()
    file = upload(editor, topic).json()
    changed = use(editor, content, file).json()
    assert (changed["status"], changed["media_ids"]) == ("draft", [file["id"]])
    content = send(editor, changed).json()
    changed = change(editor, content, caption="New").json()  # also during the review
    assert changed["status"] == "draft"


def test_rejected_content_is_closed(editor, draft, topic):
    content = send(editor, draft()).json()
    [content] = judge(editor, [content], "rejected").json()
    file = upload(editor, topic).json()
    answers = [
        change(editor, content, caption="Again"),
        use(editor, content, file),
        rewrite(editor, content, "Again"),
        send(editor, content),
        judge(editor, [content], "approved"),
        remove(editor, content),
    ]
    assert [answer.status_code for answer in answers] == [409] * 6
    assert get(editor, content)["caption"] == "Text"


def test_approving_several_together(editor, draft):
    contents = [send(editor, draft(name)).json() for name in ("linkedin", "facebook")]
    old = contents[0] | {"version": contents[0]["version"] - 1}
    assert judge(editor, [old, contents[1]], "approved").status_code == 409
    for action in ("rejected", "revision_requested"):
        assert judge(editor, contents, action, "All").status_code == 422
    assert judge(editor, [contents[0]] * 2, "approved").status_code == 422
    assert judge(editor, [], "approved").status_code == 422
    assert judge(editor, contents, "submitted").status_code == 422
    assert {get(editor, c)["status"] for c in contents} == {"in_review"}
    done = judge(editor, contents, "approved").json()
    assert [content["status"] for content in done] == ["approved"] * 2


def test_a_changed_topic_needs_both_approvals_again(editor, draft, topic):
    content = send(editor, draft()).json()
    [content] = judge(editor, [content], "approved").json()
    assert not content["from_older_topic"]
    changed = edit(editor, topic, text="Other").json()
    content = get(editor, content)
    assert (content["status"], content["from_older_topic"]) == ("approved", True)
    assert send(editor, content).status_code == 409
    act(editor, [changed], "approved")
    content = send(editor, content).json()
    assert judge(editor, [content | {"topic_version": 1}], "approved").status_code == 409
    [content] = judge(editor, [content], "approved").json()
    assert (content["status"], content["from_older_topic"]) == ("approved", False)


# Who may do what


@pytest.mark.parametrize("role", [*Role, None])
def test_roles(sign_in, two_companies, editor, draft, topic, role):
    """All five roles. None is the Super Admin."""
    content, media = draft(), upload(editor, topic).json()
    client = sign_in(role, two_companies[0])
    topic_url = f"/api/topics/{topic['id']}"
    for url in (
        "/api/platforms",
        f"{topic_url}/contents",
        f"{topic_url}/media",
        f"/api/contents/{content['id']}",
        f"/api/media/{media['id']}/file",
    ):
        assert client.get(url).status_code == (403 if role is None else 200), url
    can_edit = role in set(Role) - {Role.VIEWER}
    answers = [
        change(client, content, caption="New"),
        use(client, get(editor, content), media),
        use(client, get(editor, content)),
        rewrite(client, get(editor, content), "Shorter"),
        choose(client, topic, "x"),
        upload(client, topic),
        client.delete(f"/api/media/{media['id']}"),
        remove(client, draft("facebook")),
        send(client, facebook := draft("facebook")),
        judge(client, [get(editor, facebook)], "approved"),
    ]
    expected = [200, 200, 200, 202, 202, 201, 204, 204, 200, 200]
    expected = expected if can_edit else [403] * 10
    assert [answer.status_code for answer in answers] == expected


def test_another_company_reaches_nothing(
    sign_in, two_companies, editor, draft, topic, storage_dir
):
    media = upload(editor, topic).json()
    content = use(editor, draft(), media).json()
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])
    assert other.get("/api/contents", params=MONTH).json() == []
    answers = [
        other.get(f"/api/topics/{topic['id']}/contents"),
        other.get(f"/api/topics/{topic['id']}/media"),
        send(other, content),
        judge(other, [content], "approved"),
        other.get(f"/api/contents/{content['id']}"),
        other.get(f"/api/media/{media['id']}/file"),
        change(other, content, caption="Stolen"),
        use(other, content),
        rewrite(other, content, "x"),
        remove(other, content),
        choose(other, topic, "x"),
        upload(other, topic),
        other.delete(f"/api/media/{media['id']}"),
    ]
    assert {answer.status_code for answer in answers} == {404}
    assert get(editor, content) == content
    assert len(stored_files(storage_dir)) == 1


def test_at_the_same_moment(test_engine, storage_dir, monkeypatch):
    """Uses real connections: four uploads for the last place, and then one person
    removes a file while others choose it. It never disappears unnoticed."""
    monkeypatch.setattr(storage, "MAX_COMPANY_MEDIA_BYTES", 1000)
    results = []

    def together(*work):
        start = threading.Barrier(len(work))

        def run(one):
            try:
                with CompanySession(test_engine, expire_on_commit=False) as db:
                    db.enter_company(company.id)
                    db.scalar(select(func.count(Media.id)))  # an old view of the data
                    start.wait(10)
                    one(db)
                    results.append("done")
            except HTTPException as error:
                results.append(error.status_code)
            except Exception as error:
                results.append(error)

        threads = [threading.Thread(target=run, args=(one,)) for one in work]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)

    try:
        with Session(test_engine, expire_on_commit=False) as db:
            company = Company(name="Race")
            user = User(email="m@x.example", full_name="M", password_hash="x")
            db.add_all([company, user])
            db.flush()
            strategy = new_strategy(company.id, user.id)
            db.add(strategy)
            db.flush()
            topic = new_topic(company.id, user.id, strategy.id)
            db.add(topic)
            db.flush()
            contents = [
                Content(
                    company_id=company.id,
                    topic_id=topic.id,
                    topic_version=1,
                    platform=platform,
                    status=S.DRAFT,
                    requested_by_id=user.id,
                )
                for platform in list(Platform)[:3]
            ]
            db.add_all(contents)
            db.commit()
        account = Account(user, company, Role.COMPANY_ADMIN)

        def save(number):
            def work(db):
                row = Media(topic_id=topic.id, name="a.jpg", kind="jpg", size=600)
                row.storage_key, row.uploaded_by_id = str(number), user.id
                media._save(db, row, account, None)

            return work

        together(*(save(number) for number in range(4)))
        assert sorted(results, key=str) == [409, 409, 409, "done"]

        with Session(test_engine) as db:
            file_id = db.scalar(select(Media.id))
        results.clear()

        def use_it(content):
            def work(db):
                choose_media(db, content.id, 1, {file_id})
                db.commit()

            return work

        together(
            *(use_it(content) for content in contents),
            lambda db: media.remove(file_id, account, None, db),
        )
        with Session(test_engine) as db:
            used = len(db.scalars(select(ContentMedia.id)).all())
            left = len(db.scalars(select(Media.id)).all())
        # Either the file stays for everybody who chose it, or it was removed first.
        assert (left, used, sorted(results, key=str)) in (
            (1, 3, [409, "done", "done", "done"]),
            (0, 0, [404, 404, 404, "done"]),
        )
    finally:
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))
