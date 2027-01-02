"""Checks that go through every API at once, so that a new one is not forgotten."""

import re

import pytest

from app.main import app
from app.models import Role

ADMIN, MANAGER, SOCIAL, VIEWER = (
    Role.COMPANY_ADMIN,
    Role.MARKETING_MANAGER,
    Role.SOCIAL_MEDIA_MANAGER,
    Role.VIEWER,
)
EVERYONE = {ADMIN, MANAGER, SOCIAL, VIEWER}

# Who may use which API, written out separately from the code on purpose.
# Every other GET is for everyone in the company, and for nobody else.
ONLY_ADMIN = {
    "GET /team",
    "GET /team/roles",
    "GET /team/invitations",
    "POST /team/invitations",
    "DELETE /team/invitations/{invitation_id}",
    "PATCH /team/{user_id}",
    "DELETE /team/{user_id}",
    "POST /team/{user_id}/reset-link",
    "GET /audit-log",
    "PUT /company",
    "GET /company/connections",
}
LISTS = ("products", "audiences", "objectives", "marketing_goals")
ADMIN_AND_MANAGER = {
    "PUT /profile",
    "PUT /brand",
    *(f"POST /profile/{name}" for name in LISTS),
    *(f"PUT /profile/{name}/{{item_id}}" for name in LISTS),
    *(f"DELETE /profile/{name}/{{item_id}}" for name in LISTS),
    "POST /documents",
    "PATCH /documents/{document_id}/sections/{section_id}",
    "DELETE /documents/{document_id}",
    "POST /knowledge/website",
    "POST /competitors",
    "PUT /competitors/{competitor_id}",
    "POST /competitors/{competitor_id}/confirm",
    "DELETE /competitors/{competitor_id}",
    "POST /research/market",
    "POST /research/suggestions",
    "POST /research/competitors/{competitor_id}",
    "PATCH /research/findings/{finding_id}",
    "POST /business/preview",
    "POST /business/imports",
    "DELETE /business/imports/{import_id}",
    "POST /business/reports",
    "POST /strategies",
    "PUT /strategies/{strategy_id}",
    "POST /strategies/{strategy_id}/submit",
    "POST /strategies/{strategy_id}/decision",
    "POST /strategies/{strategy_id}/new-version",
}
NOT_VIEWER = {
    "POST /topics",
    "POST /topics/plans",
    "POST /topics/decision",
    "PUT /topics/{topic_id}",
    "POST /topics/{topic_id}/rewrite",
    "POST /topics/{topic_id}/contents",
    "POST /topics/{topic_id}/media",
    "POST /media",
    "DELETE /media/{media_id}",
    "POST /quick-posts",
    "POST /ideas/saved",
    "DELETE /ideas/saved/{idea_id}",
    "POST /quick-posts/check",
    "POST /quick-posts/draft",
    "POST /quick-posts/titles",
    "PUT /contents/{content_id}",
    "PUT /contents/{content_id}/media",
    "DELETE /contents/{content_id}",
    "POST /contents/{content_id}/rewrite",
    "POST /contents/{content_id}/submit",
    "POST /contents/decision",
    "POST /contents/{content_id}/post",
    "PUT /posts/{post_id}",
    "POST /posts/{post_id}/cancel",
    "GET /posts/{post_id}/by-hand",
    "POST /posts/{post_id}/by-hand",
    "POST /posts/{post_id}/not-by-hand",
}
ADMIN_AND_SOCIAL = {
    "POST /accounts/buffer/sign-in",
    "GET /accounts/buffer/callback",
    "POST /accounts/buffer/sign-out",
    "POST /accounts/meta/sign-in",
    "GET /accounts/meta/callback",
    "POST /accounts/meta/sign-out",
    "GET /accounts/{platform}/channels",
    "POST /accounts/{platform}/connect",
    "POST /accounts/{platform}/disconnect",
}
ASKS_ONLY = {"POST /knowledge/search", "POST /ideas/search"}  # changes nothing
SUPER_ADMIN = {"GET /companies", "PATCH /companies/{company_id}"}
# For every person who is signed in, or for nobody in particular.
OWN_ACCOUNT = re.compile(r"\w+ /auth/")

ALL = sorted(
    f"{method.upper()} {path.removeprefix('/api')}"
    for path, operations in app.openapi()["paths"].items()
    for method in operations
    if path != "/health"
)


def allowed_roles(name: str) -> set[Role]:
    if name in SUPER_ADMIN:
        return set()
    for group, roles in (
        (ONLY_ADMIN, {ADMIN}),
        (ADMIN_AND_MANAGER, {ADMIN, MANAGER}),
        (NOT_VIEWER, {ADMIN, MANAGER, SOCIAL}),
        (ADMIN_AND_SOCIAL, {ADMIN, SOCIAL}),
    ):
        if name in group:
            return roles
    assert name.startswith("GET ") or name in ASKS_ONLY, f"Decide who may use {name}"
    return EVERYONE


def ask(client, name: str):
    """With an ID that does not exist, and without a body."""
    method, path = name.split()
    url = re.sub(r"\{\w+_id\}", "999999", path).replace("{platform}", "x")
    return client.request(method, f"/api{url}")


@pytest.mark.parametrize("role", [*EVERYONE, None], ids=str)
def test_every_api_checks_the_role(sign_in, two_companies, role):
    client = sign_in(role, two_companies[0])
    checked = 0
    for name in ALL:
        if OWN_ACCOUNT.match(name):
            continue
        allowed = name in SUPER_ADMIN if role is None else role in allowed_roles(name)
        if not allowed:
            assert ask(client, name).status_code == 403, name
        elif name.startswith("GET "):
            assert ask(client, name).status_code in (200, 404, 422), name
        checked += 1
    assert checked > 90


def test_the_lists_above_have_no_old_names():
    groups = (ONLY_ADMIN, ADMIN_AND_MANAGER, NOT_VIEWER, ADMIN_AND_SOCIAL, ASKS_ONLY)
    names = [name for group in (*groups, SUPER_ADMIN) for name in group]
    assert set(names) <= set(ALL)
    assert len(names) == len(set(names))


def test_every_change_from_another_website_is_refused(sign_in, two_companies):
    client = sign_in(ADMIN, two_companies[0])
    client.headers["Origin"] = "https://evil.example"
    for name in ALL:
        if not name.startswith("GET "):
            response = ask(client, name)
            assert response.status_code == 403, name
            assert response.json()["detail"] == "Request not allowed.", name


@pytest.mark.parametrize("path", ["/api/auth/me", "/api/dashboard", "/health"])
def test_safe_headers(sign_in, two_companies, path):
    response = sign_in(ADMIN, two_companies[0]).get(path)
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "same-origin"
    assert response.headers["cache-control"] == "no-store"


def test_refusals_have_the_headers_too(browser):
    response = browser().get("/api/dashboard")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


# Settings


def test_changing_your_own_name(sign_in, two_companies):
    client = sign_in(VIEWER, two_companies[0])
    response = client.put("/api/auth/me", json={"full_name": "  Vera Viewer "})
    assert response.json()["user"]["full_name"] == "Vera Viewer"
    assert client.get("/api/auth/me").json()["user"]["full_name"] == "Vera Viewer"
    for name in ("", " ", "x" * 201):
        answer = client.put("/api/auth/me", json={"full_name": name})
        assert answer.status_code == 422
    admin = sign_in(ADMIN, two_companies[0])
    entry = admin.get("/api/audit-log").json()
    entry = next(row for row in entry if row["action"] == "name_changed")
    assert entry["user_name"] == "Vera Viewer"


def test_the_super_admin_can_change_their_name(sign_in):
    client = sign_in()
    response = client.put("/api/auth/me", json={"full_name": "Olga"})
    assert response.json()["user"]["full_name"] == "Olga"


def test_only_your_own_name_can_change(sign_in, two_companies):
    client = sign_in(VIEWER, two_companies[0])
    body = {"full_name": "V", "email": "new@example.com", "is_super_admin": True}
    user = client.put("/api/auth/me", json=body).json()["user"]
    assert user["email"] != "new@example.com" and user["is_super_admin"] is False


def test_connections_say_what_is_mock(sign_in, two_companies):
    client = sign_in(ADMIN, two_companies[0])
    response = client.get("/api/company/connections")
    answer = response.json()
    assert (answer["ai_is_mock"], answer["social_is_mock"]) == (True, True)
    for secret in ("password", "key", "root", "token"):
        assert secret not in response.text.lower()


def test_the_role_overview(sign_in, two_companies):
    answer = sign_in(ADMIN, two_companies[0]).get("/api/team/roles").json()
    assert set(answer) == set(EVERYONE)
    assert "publish" in answer["marketing_manager"]
    assert "connect_accounts" not in answer["marketing_manager"]
    assert sorted(answer["viewer"]) == ["view_company", "view_intelligence"]
