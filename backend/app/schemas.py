"""Shapes of the data that the API accepts and returns."""

from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    StringConstraints,
)

from app.models import CompanyStatus, Role

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
# The upper limit stops very long inputs from wasting processor time.
NewPassword = Annotated[str, StringConstraints(min_length=10, max_length=128)]
Token = Annotated[str, StringConstraints(max_length=128)]


class RegisterRequest(BaseModel):
    company_name: Name
    full_name: Name
    email: Email
    password: NewPassword


class LoginRequest(BaseModel):
    email: Email
    password: Annotated[str, StringConstraints(max_length=128)]


class UserInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    is_super_admin: bool


class CompanyInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class AccountInfo(BaseModel):
    """Who is signed in. Company and role are empty for a Super Admin."""

    model_config = ConfigDict(from_attributes=True)

    user: UserInfo
    company: CompanyInfo | None
    role: Role | None


class ResetPasswordRequest(BaseModel):
    token: Token
    password: NewPassword


class SingleUseLink(BaseModel):
    url: str
    expires_at: datetime


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    user_name: str | None
    details: dict | None
    ip_address: str | None
    created_at: datetime


class ChangePasswordRequest(BaseModel):
    current_password: Annotated[str, StringConstraints(max_length=128)]
    new_password: NewPassword


class TeamMember(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    role: Role


class RoleChange(BaseModel):
    role: Role


class InviteRequest(BaseModel):
    email: Email
    role: Role


class InvitationInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: Role
    expires_at: datetime


class InvitationToken(BaseModel):
    token: Token


class InvitationDetails(BaseModel):
    company_name: str
    email: str
    role: Role
    has_account: bool


class AcceptInvitation(BaseModel):
    token: Token
    full_name: Name | None = None  # needed only for a new account
    password: NewPassword


class CompanyListing(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    status: CompanyStatus
    created_at: datetime


class CompanyStatusChange(BaseModel):
    status: CompanyStatus
