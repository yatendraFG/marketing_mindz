"""Shapes of the data that the API accepts and returns."""

from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    StringConstraints,
)

from app.models import Role

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
# The upper limit stops very long inputs from wasting processor time.
NewPassword = Annotated[str, StringConstraints(min_length=10, max_length=128)]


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
