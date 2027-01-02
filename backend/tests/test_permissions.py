import re

import pytest
from sqlalchemy import update

from app.main import app
from app.models import Membership, Role
from app.permissions import ROLE_PERMISSIONS, SUPER_ADMIN_PERMISSIONS, Permission

# The approved role table, written out separately from the code on purpose.
# Order: Company Admin, Marketing Manager, Social Media Manager, Viewer.
APPROVED = {
    "manage_companies": "....",
    "manage_company": "Y...",
    "view_audit_log": "Y...",
    "edit_profile": "YY..",
    "run_research": "YY..",
    "edit_strategies": "YY..",
    "review_strategies": "YY..",
    "view_intelligence": "YYYY",
    "edit_topics": "YYY.",
    "review_topics": "YYY.",
    "edit_content": "YYY.",
    "review_content": "YYY.",
    "connect_accounts": "Y.Y.",
    "publish": "YYY.",
    "view_company": "YYYY",
}
ROLES = [
    Role.COMPANY_ADMIN,
    Role.MARKETING_MANAGER,
    Role.SOCIAL_MEDIA_MANAGER,
    Role.VIEWER,
]
# Everything else must refuse visitors who are not signed in.
PUBLIC = {
    "/health",
    "/api/auth/register",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/forgot-password",
    "/api/auth/reset-password",
    "/api/auth/invitation",
    "/api/auth/accept-invitation",
}


@pytest.mark.parametrize("permission", list(Permission))
def test_roles_match_the_approved_table(permission):
    allowed = "".join(
        "Y" if permission in ROLE_PERMISSIONS[role] else "." for role in ROLES
    )
    assert allowed == APPROVED[permission]


def test_super_admin_can_only_manage_companies():
    assert SUPER_ADMIN_PERMISSIONS == {Permission.MANAGE_COMPANIES}


def test_every_other_api_needs_a_login(browser):
    client = browser()
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        for method in operations:
            url = re.sub(r"\{\w+_id\}", "1", path).replace("{platform}", "x")
            assert "{" not in url, f"Add a value for the parameter in {path}"
            assert client.request(method, url).status_code == 401, (method, path)
            checked += 1
    assert checked >= 3


@pytest.mark.parametrize("role", [*ROLES, None])
def test_only_a_company_admin_reads_the_audit_log(sign_in, two_companies, role):
    client = sign_in(role, two_companies[0])
    expected = 200 if role is Role.COMPANY_ADMIN else 403
    assert client.get("/api/audit-log").status_code == expected


def test_a_role_change_works_at_once(sign_in, two_companies, db):
    client = sign_in(Role.COMPANY_ADMIN, two_companies[0])
    assert client.get("/api/audit-log").status_code == 200
    db.execute(update(Membership).values(role=Role.VIEWER))
    db.commit()
    assert client.get("/api/audit-log").status_code == 403
