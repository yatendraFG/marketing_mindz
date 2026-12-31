"""Commands for the person who runs this PC. Not reachable from the website.

    .\\venv\\Scripts\\python.exe backend\\manage.py reset-link someone@example.com
"""

import argparse
import sys

from sqlalchemy import select

from app import audit
from app.auth import enter_company_of
from app.database import engine
from app.models import User
from app.passwords import create_reset_link
from app.tenancy import CompanySession


def reset_link(db: CompanySession, email: str) -> str:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        sys.exit("No account has this email.")
    url, expires_at = create_reset_link(db, user, created_by=None)
    enter_company_of(db, user.id)
    audit.record(
        db, "reset_link_created", details={"email": user.email, "by": "server PC"}
    )
    db.commit()
    return f"Single-use link, valid until {expires_at:%Y-%m-%d %H:%M} UTC:\n{url}"


def main() -> None:
    parser = argparse.ArgumentParser(prog="manage.py")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("reset-link", help="link to set a new password")
    command.add_argument("email")
    arguments = parser.parse_args()
    with CompanySession(engine) as db:
        print(reset_link(db, arguments.email))


if __name__ == "__main__":
    main()
