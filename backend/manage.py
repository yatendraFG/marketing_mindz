"""Commands for the person who runs this PC. Not reachable from the website.

    .\\venv\\Scripts\\python.exe backend\\manage.py create-super-admin you@example.com
    .\\venv\\Scripts\\python.exe backend\\manage.py reset-link someone@example.com
"""

import argparse
import getpass
import sys

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from app import audit
from app.auth import enter_company_of
from app.database import engine
from app.models import User
from app.passwords import create_reset_link
from app.schemas import Email, Name, NewPassword
from app.security import hash_password
from app.tenancy import CompanySession


def _find_user(db: CompanySession, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def reset_link(db: CompanySession, email: str) -> str:
    user = _find_user(db, email)
    if user is None:
        sys.exit("No account has this email.")
    url, expires_at = create_reset_link(db, user, created_by=None)
    enter_company_of(db, user.id)
    audit.record(
        db, "reset_link_created", details={"email": user.email, "by": "server PC"}
    )
    db.commit()
    return f"Single-use link, valid until {expires_at:%Y-%m-%d %H:%M} UTC:\n{url}"


def create_super_admin(
    db: CompanySession, email: str, full_name: str, password: str
) -> str:
    try:
        email = TypeAdapter(Email).validate_python(email.strip())
        full_name = TypeAdapter(Name).validate_python(full_name)
        password = TypeAdapter(NewPassword).validate_python(password)
    except ValidationError as error:
        sys.exit(f"Not created: {error.errors()[0]['msg']}")
    if _find_user(db, email):
        sys.exit("Not created: this email already has an account.")
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        is_super_admin=True,
    )
    db.add(user)
    db.flush()
    audit.record(db, "super_admin_created", user_id=user.id, details={"email": email})
    db.commit()
    return f"Super Admin created: {email}"


def main() -> None:
    parser = argparse.ArgumentParser(prog="manage.py")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("create-super-admin", "account that manages companies on the platform"),
        ("reset-link", "link to set a new password"),
    ):
        commands.add_parser(name, help=text).add_argument("email")
    arguments = parser.parse_args()

    with CompanySession(engine) as db:
        if arguments.command == "reset-link":
            print(reset_link(db, arguments.email))
            return
        full_name = input("Full name: ")
        password = getpass.getpass("Password, at least 10 characters (not shown): ")
        if password != getpass.getpass("The same password again: "):
            sys.exit("Not created: the passwords are different.")
        print(create_super_admin(db, arguments.email, full_name, password))


if __name__ == "__main__":
    main()
