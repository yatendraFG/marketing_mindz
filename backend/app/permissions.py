"""What each role may do. Every API checks this one list."""

import enum
from collections.abc import Callable

from fastapi import HTTPException, status

from app.auth import Account, CurrentAccount
from app.models import Role


class Permission(enum.StrEnum):
    # Platform (Super Admin)
    MANAGE_COMPANIES = "manage_companies"
    # Company
    MANAGE_COMPANY = "manage_company"  # settings, team and roles
    VIEW_AUDIT_LOG = "view_audit_log"
    EDIT_PROFILE = "edit_profile"  # profile, brand and documents
    RUN_RESEARCH = "run_research"
    EDIT_STRATEGIES = "edit_strategies"
    REVIEW_STRATEGIES = "review_strategies"  # approve, reject, request revision
    VIEW_INTELLIGENCE = "view_intelligence"  # research and strategies
    EDIT_TOPICS = "edit_topics"
    REVIEW_TOPICS = "review_topics"  # approve, reject, request revision
    EDIT_CONTENT = "edit_content"  # platforms, content and media
    REVIEW_CONTENT = "review_content"
    CONNECT_ACCOUNTS = "connect_accounts"
    PUBLISH = "publish"  # publish, schedule, cancel and retry
    VIEW_COMPANY = "view_company"  # dashboard, calendar and analytics


P = Permission

_VIEWER = {P.VIEW_INTELLIGENCE, P.VIEW_COMPANY}
_CONTENT_WORK = {
    P.EDIT_TOPICS,
    P.REVIEW_TOPICS,
    P.EDIT_CONTENT,
    P.REVIEW_CONTENT,
    P.PUBLISH,
}
_SOCIAL_MEDIA_MANAGER = _VIEWER | _CONTENT_WORK | {P.CONNECT_ACCOUNTS}
_MARKETING_MANAGER = (
    _VIEWER
    | _CONTENT_WORK
    | {P.EDIT_PROFILE, P.RUN_RESEARCH, P.EDIT_STRATEGIES, P.REVIEW_STRATEGIES}
)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset(_VIEWER),
    Role.SOCIAL_MEDIA_MANAGER: frozenset(_SOCIAL_MEDIA_MANAGER),
    Role.MARKETING_MANAGER: frozenset(_MARKETING_MANAGER),
    Role.COMPANY_ADMIN: frozenset(
        _SOCIAL_MEDIA_MANAGER
        | _MARKETING_MANAGER
        | {P.MANAGE_COMPANY, P.VIEW_AUDIT_LOG}
    ),
}
# Deliberately nothing about companies' private data.
SUPER_ADMIN_PERMISSIONS = frozenset({P.MANAGE_COMPANIES})


def permissions_of(account: Account) -> frozenset[Permission]:
    if account.user.is_super_admin:
        return SUPER_ADMIN_PERMISSIONS
    return ROLE_PERMISSIONS[account.role]


def require(permission: Permission) -> Callable[..., Account]:
    """Use as Depends(require(...)) on an API to protect it."""

    def check(account: CurrentAccount) -> Account:
        if permission not in permissions_of(account):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Your role does not allow this."
            )
        return account

    return check
