import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import security
from app.auth import SESSION_COOKIE, SESSION_LIFETIME
from app.database import get_db
from app.main import app
from app.models import (
    AuditLog,
    Base,
    BusinessProfile,
    Company,
    LoginSession,
    Membership,
    Objective,
    Role,
    User,
    utc_now,
)
from app.tenancy import CompanySession

PROFILE = {
    "about": "We bake fresh bread.",
    "website": "https://bakery.example/",
    "location": "Pune",
    "industry": "Bakery",
    "category": "Artisan bakery",
    "target_market": "Families in Pune",
    "platforms": ["facebook", "instagram"],
    "language": "Hindi",
}
BRAND = {
    "voice": "Warm and simple",
    "dos": "Talk about freshness",
    "donts": "No jokes about health",
    "preferred_words": ["fresh", "ताज़ा"],
    "banned_words": ["cheap"],
}
# For every list: a new entry, and a changed one.
LISTS = {
    "products": (
        {"kind": "product", "name": "Bread", "description": "Sourdough"},
        {"kind": "service", "name": "Catering", "description": None},
    ),
    "audiences": (
        {"name": "Parents", "needs": "Healthy breakfast"},
        {"name": "Offices", "needs": None},
    ),
    "objectives": (
        {"description": "Open a second shop"},
        {"description": "Sell online"},
    ),
    "marketing_goals": (
        {"description": "More orders from Instagram"},
        {"description": "Reach offices"},
    ),
}
EDITORS = {Role.COMPANY_ADMIN, Role.MARKETING_MANAGER}


@pytest.fixture
def editor(sign_in, two_companies):
    return sign_in(Role.MARKETING_MANAGER, two_companies[0])


def actions(db):
    db.expire_all()
    entries = db.scalars(select(AuditLog).order_by(AuditLog.id))
    return [(e.action, e.details) for e in entries if e.action != "login"]


@pytest.mark.parametrize(
    ("url", "values"), [("/api/profile", PROFILE), ("/api/brand", BRAND)]
)
def test_save_and_change(editor, db, url, values):
    empty = editor.get(url).json()
    assert empty["version"] == 0
    assert not any(empty[name] for name in values)

    saved = editor.put(url, json=values | {"version": 0})
    assert saved.status_code == 200
    assert saved.json() == values | {"version": 1}
    assert editor.get(url).json() == saved.json()

    # Saving the same thing again changes nothing and adds nothing to the log.
    assert editor.put(url, json=saved.json()).json()["version"] == 1
    first = next(iter(values))
    changed = editor.put(url, json=saved.json() | {first: "  New text  "}).json()
    assert (changed[first], changed["version"]) == ("New text", 2)

    action = {"/api/profile": "profile_changed", "/api/brand": "brand_changed"}[url]
    assert actions(db) == [
        (action, {"fields": list(values)}),
        (action, {"fields": [first]}),
    ]


@pytest.mark.parametrize(
    ("url", "values"), [("/api/profile", PROFILE), ("/api/brand", BRAND)]
)
def test_an_old_version_cannot_overwrite_a_newer_one(
    editor, sign_in, two_companies, url, values
):
    colleague = sign_in(Role.COMPANY_ADMIN, two_companies[0])
    assert editor.put(url, json=values | {"version": 0}).status_code == 200
    first = next(iter(values))
    late = colleague.put(url, json=values | {"version": 0, first: "Lost?"})
    assert late.status_code == 409
    assert "Someone else changed this" in late.json()["detail"]
    assert editor.get(url).json()[first] == values[first]


@pytest.mark.parametrize("name", LISTS)
def test_lists(editor, db, name):
    url, (new, changed) = f"/api/profile/{name}", LISTS[name]
    assert editor.get(url).json() == []
    item = editor.post(url, json=new)
    assert item.status_code == 201
    item = item.json()
    assert item == new | {"id": item["id"], "version": 1}
    second = editor.post(url, json=changed).json()
    assert editor.get(url).json() == [item, second]  # in the order they were added

    item_url = f"{url}/{item['id']}"
    assert editor.put(item_url, json=new | {"version": 1}).json()["version"] == 1
    saved = editor.put(item_url, json=changed | {"version": 1}).json()
    assert saved == changed | {"id": item["id"], "version": 2}

    # Old versions can neither change nor remove it.
    assert editor.put(item_url, json=new | {"version": 1}).status_code == 409
    assert editor.delete(item_url, params={"version": 1}).status_code == 409
    assert editor.delete(item_url, params={"version": 2}).status_code == 204
    assert editor.delete(item_url, params={"version": 2}).status_code == 404
    assert editor.put(item_url, json=new | {"version": 2}).status_code == 404
    assert editor.get(url).json() == [second]
    assert [action for action, _ in actions(db)] == [
        f"{name}_added",
        f"{name}_added",
        f"{name}_changed",
        f"{name}_removed",
    ]


@pytest.mark.parametrize("role", [*Role, None])
def test_who_may_see_and_change(sign_in, two_companies, db, role):
    """All five roles, on every address. None is the Super Admin."""
    objective = Objective(company_id=two_companies[0].id, description="Grow")
    db.add(objective)
    db.commit()
    item = f"/api/profile/objectives/{objective.id}"
    client = sign_in(role, two_companies[0])

    for path in ("profile", "profile/missing", "brand", "company", "company/time-zones"):
        expected = 403 if role is None else 200
        assert client.get(f"/api/{path}").status_code == expected, path
    for name, (new, _) in LISTS.items():
        url = f"/api/profile/{name}"
        assert client.get(url).status_code == (403 if role is None else 200)
        assert client.post(url, json=new).status_code == (
            201 if role in EDITORS else 403
        )
    allowed = 200 if role in EDITORS else 403
    for url, values in (("/api/profile", PROFILE), ("/api/brand", BRAND)):
        assert client.put(url, json=values | {"version": 0}).status_code == allowed
    change = {"description": "Shrink", "version": 1}
    assert client.put(item, json=change).status_code == allowed
    assert client.delete(item, params={"version": 2}).status_code == (
        204 if role in EDITORS else 403
    )
    settings = {"name": "Renamed", "time_zone": "Europe/Paris"}
    assert client.put("/api/company", json=settings).status_code == (
        200 if role is Role.COMPANY_ADMIN else 403
    )


def test_another_company_sees_and_reaches_nothing(editor, sign_in, two_companies):
    editor.put("/api/profile", json=PROFILE | {"version": 0})
    editor.put("/api/brand", json=BRAND | {"version": 0})
    ids = {
        name: editor.post(f"/api/profile/{name}", json=new).json()["id"]
        for name, (new, _) in LISTS.items()
    }
    other = sign_in(Role.COMPANY_ADMIN, two_companies[1])

    assert other.get("/api/profile").json()["about"] is None
    assert other.get("/api/brand").json()["voice"] is None
    assert len(other.get("/api/profile/missing").json()["required"]) == 6
    for name, item_id in ids.items():
        url = f"/api/profile/{name}"
        assert other.get(url).json() == []
        values = LISTS[name][1] | {"version": 1}
        assert other.put(f"{url}/{item_id}", json=values).status_code == 404
        gone = other.delete(f"{url}/{item_id}", params={"version": 1})
        assert gone.status_code == 404
        assert len(editor.get(url).json()) == 1

    # Naming another company in the request makes no difference.
    sneaky = {"description": "Mine", "company_id": two_companies[0].id}
    assert other.post("/api/profile/objectives", json=sneaky).status_code == 201
    assert len(editor.get("/api/profile/objectives").json()) == 1


def test_what_is_missing(editor):
    def missing():
        return editor.get("/api/profile/missing").json()

    assert missing() == {
        "required": [
            "about",
            "industry",
            "target_market",
            "products",
            "audiences",
            "objectives",
        ],
        "recommended": [
            "category",
            "website",
            "location",
            "marketing_goals",
            "brand_voice",
            "brand_dos",
            "brand_donts",
        ],
    }
    # Only spaces is the same as empty.
    values = {"about": "Bread", "industry": "   ", "version": 0}
    editor.put("/api/profile", json=values)
    assert missing()["required"][0] == "industry"

    editor.put("/api/profile", json=PROFILE | {"version": 1})
    item = editor.post("/api/profile/products", json=LISTS["products"][0]).json()
    for name in ("audiences", "objectives"):
        editor.post(f"/api/profile/{name}", json=LISTS[name][0])
    assert missing()["required"] == []
    editor.put("/api/brand", json=BRAND | {"version": 0})
    assert missing()["recommended"] == ["marketing_goals"]
    editor.post("/api/profile/marketing_goals", json=LISTS["marketing_goals"][0])
    assert missing() == {"required": [], "recommended": []}

    url = f"/api/profile/products/{item['id']}"
    editor.delete(url, params={"version": 1})
    assert missing()["required"] == ["products"]


@pytest.mark.parametrize(
    ("typed", "saved"),
    [
        ("bakery.example", "https://bakery.example/"),
        (" http://bakery.example/shop?a=1 ", "http://bakery.example/shop?a=1"),
        ("", None),
    ],
)
def test_websites_that_are_accepted(editor, typed, saved):
    response = editor.put("/api/profile", json={"website": typed, "version": 0})
    assert response.json()["website"] == saved


@pytest.mark.parametrize(
    "typed",
    [
        "javascript:alert(1)",
        "ftp://bakery.example",
        "file:///c:/secret.txt",
        "https://me:hunter2@bakery.example",
        "bakery",
        "two words.example",
        "https://bakery.example/" + "a" * 480,
    ],
)
def test_websites_that_are_refused(editor, typed):
    response = editor.put("/api/profile", json={"website": typed, "version": 0})
    assert response.status_code == 422
    assert "hunter2" not in response.text
    assert not response.json()["detail"][0]["message"].startswith("Value error")


@pytest.mark.parametrize(
    ("method", "path", "values"),
    [
        ("PUT", "/profile", {"about": "a" * 5001, "version": 0}),
        ("PUT", "/profile", {"about": "No version"}),
        ("PUT", "/brand", {"banned_words": ["a" * 101], "version": 0}),
        ("PUT", "/brand", {"banned_words": [" "], "version": 0}),
        ("POST", "/profile/products", {"kind": "idea", "name": "Bread"}),
        ("POST", "/profile/products", {"kind": "product", "name": " "}),
        ("POST", "/profile/objectives", {"description": " "}),
    ],
)
def test_bad_input_is_refused(editor, method, path, values):
    assert editor.request(method, f"/api{path}", json=values).status_code == 422


def test_the_longest_text_fits_in_the_database(editor):
    text = "🌱" * 5000  # 4 bytes each
    saved = editor.put("/api/profile", json={"about": text, "version": 0})
    assert saved.json()["about"] == text


def test_word_lists(editor):
    words = {"preferred_words": [" Fresh ", "Local", "fresh"], "version": 0}
    saved = editor.put("/api/brand", json=words).json()
    assert saved["preferred_words"] == ["Fresh", "Local"]

    both = {"preferred_words": ["Fresh"], "banned_words": ["fresh"], "version": 1}
    refused = editor.put("/api/brand", json=both)
    assert refused.status_code == 422
    assert "both preferred and banned" in refused.json()["detail"][0]["message"]


def test_company_settings(sign_in, two_companies, db):
    admin = sign_in(Role.COMPANY_ADMIN, two_companies[0])
    assert admin.get("/api/company").json() == {
        "name": "First",
        "time_zone": "Asia/Kolkata",
    }
    zones = admin.get("/api/company/time-zones").json()
    assert {"Asia/Kolkata", "America/New_York", "UTC"} <= set(zones)

    new = {"name": "First Bakery", "time_zone": "Asia/Dubai"}
    assert admin.put("/api/company", json=new).json() == new
    assert admin.put("/api/company", json=new).status_code == 200
    assert admin.get("/api/auth/me").json()["company"]["name"] == "First Bakery"
    assert actions(db) == [
        ("company_settings_changed", {"fields": ["name", "time_zone"]})
    ]
    db.expire_all()
    assert two_companies[1].name == "Second"

    for bad in ({"time_zone": "Mars/Base"}, {"name": " "}):
        assert admin.put("/api/company", json=new | bad).status_code == 422


@pytest.mark.parametrize("already_there", [False, True])
def test_two_people_saving_at_the_same_moment(test_engine, already_there):
    """Uses real connections: one save wins, and the other gets the warning."""
    ready = threading.Barrier(2)

    class SlowSession(CompanySession):
        def commit(self):
            ready.wait(10)  # both have read the old version before either saves
            super().commit()

    def sessions():
        with SlowSession(test_engine, expire_on_commit=False) as session:
            yield session

    with CompanySession(test_engine) as setup:
        company = Company(name="Race")
        user = User(email="race@example.com", full_name="Race", password_hash="x")
        setup.add_all([company, user])
        setup.flush()
        setup.enter_company(company.id)
        setup.add_all(
            [
                Membership(user_id=user.id, role=Role.COMPANY_ADMIN),
                LoginSession(
                    user_id=user.id,
                    token_hash=security.hash_token("race"),
                    expires_at=utc_now() + SESSION_LIFETIME,
                ),
            ]
        )
        if already_there:
            setup.add(BusinessProfile(about="Old"))
        setup.commit()

    results = []

    def save(text):
        client = TestClient(app, cookies={SESSION_COOKIE: "race"})
        values = {"about": text, "version": int(already_there)}
        results.append((client.put("/api/profile", json=values).status_code, text))

    app.dependency_overrides[get_db] = sessions
    try:
        threads = [threading.Thread(target=save, args=(t,)) for t in ("Anna", "Ben")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert sorted(code for code, _ in results) == [200, 409]
        with test_engine.connect() as connection:
            winner = min(results)[1]
            assert connection.scalars(select(BusinessProfile.about)).all() == [winner]
            assert len(connection.execute(select(AuditLog.id)).all()) == 1
    finally:
        app.dependency_overrides.clear()
        with test_engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))
