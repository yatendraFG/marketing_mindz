"""Uses the real pages in a real browser (Microsoft Edge, not visible).

Starts its own backend and frontend on other ports, with the test database.
"""

import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from alembic import command
from playwright.sync_api import expect, sync_playwright

from app.tenancy import CompanySession
from manage import create_super_admin

from tests.conftest import PASSWORD, TEST_DATABASE, migrate

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"
API_URL = "http://127.0.0.1:8001"
SITE_URL = "http://localhost:5174"
NEW_PASSWORD = "a-brand-new-password"


def wait_until_ready(process, url):
    for _ in range(120):
        assert process.poll() is None, f"The server for {url} stopped"
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except OSError:
            time.sleep(0.25)
    pytest.fail(f"{url} did not start")


@pytest.fixture(scope="module")
def site(test_engine, tmp_path_factory):
    node = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
    vite = [node, "node_modules/vite/bin/vite.js"]
    pages = str(tmp_path_factory.mktemp("pages"))
    subprocess.run(
        [*vite, "build", "--outDir", pages, "--logLevel", "warn"],
        cwd=FRONTEND,
        check=True,
    )
    env = os.environ | {
        "DB_NAME": TEST_DATABASE,
        "FRONTEND_URL": SITE_URL,
        "BACKEND_URL": API_URL,
        "FRONTEND_PORT": SITE_URL.rsplit(":", 1)[1],
    }
    uvicorn = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8001"]
    servers = []
    try:
        servers.append(subprocess.Popen(uvicorn, cwd=BACKEND, env=env))
        servers.append(
            subprocess.Popen(
                [*vite, "preview", "--outDir", pages], cwd=FRONTEND, env=env
            )
        )
        wait_until_ready(servers[0], f"{API_URL}/health")
        wait_until_ready(servers[1], SITE_URL)
        yield SITE_URL
    finally:
        for server in servers:
            server.terminate()
            server.wait(10)
        # These tests really save data, so leave empty tables for the others.
        with test_engine.connect() as connection:
            migrate(connection, command.downgrade, "base")
            migrate(connection, command.upgrade, "head")


@pytest.fixture(scope="module")
def edge(site):
    with sync_playwright() as playwright:
        edge = playwright.chromium.launch(channel="msedge")
        yield edge
        edge.close()


@pytest.fixture
def new_page(edge, site):
    """Opens a page in a new browser with its own cookies."""
    contexts, crashes = [], []

    def open_page():
        context = edge.new_context(base_url=site)
        context.set_default_timeout(10_000)
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: crashes.append(str(error)))
        return page

    yield open_page
    for context in contexts:
        context.close()
    assert crashes == []


def register(page, company, email):
    page.goto("/register")
    page.get_by_label("Company name").fill(company)
    page.get_by_label("Your full name").fill("Asha Admin")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Register").click()
    expect(page.get_by_role("heading", name="Welcome, Asha Admin")).to_be_visible()


def sign_in(page, email, password=PASSWORD):
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Sign in").click()


def on_login_page(page):
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()


def test_register_sign_out_and_sign_in(new_page):
    page = new_page()
    register(page, "Flow Company", "flow@example.com")
    expect(page.get_by_text("Flow Company")).to_be_visible()

    page.reload()  # the login survives a reload
    expect(page.get_by_text("Flow Company")).to_be_visible()

    page.get_by_role("button", name="Sign out").click()
    on_login_page(page)

    page.goto("/team")  # private pages ask for a login, then open
    on_login_page(page)
    sign_in(page, "flow@example.com", "not-the-password")
    expect(page.get_by_role("alert")).to_be_visible()
    sign_in(page, "flow@example.com")
    expect(page.get_by_role("heading", name="Team")).to_be_visible()

    other = new_page()
    other.goto("/register")
    other.get_by_label("Company name").fill("Copy")
    other.get_by_label("Your full name").fill("Copy")
    other.get_by_label("Email").fill("flow@example.com")
    other.get_by_label("Password").fill(PASSWORD)
    other.get_by_role("button", name="Register").click()
    expect(other.get_by_role("alert")).to_be_visible()


def test_team_from_invitation_to_removal(new_page):
    admin, member = new_page(), new_page()
    register(admin, "Team Company", "boss@example.com")
    admin.get_by_role("link", name="Team", exact=True).click()
    expect(admin.get_by_role("cell", name="Asha Admin (you)")).to_be_visible()

    admin.get_by_label("Email").fill("mina@example.com")
    admin.get_by_role("button", name="Create link").click()
    link = admin.get_by_label("Invitation link for mina@example.com").input_value()
    expect(admin.get_by_text("mina@example.com, Viewer")).to_be_visible()

    member.goto(link)
    expect(member.get_by_text("Team Company")).to_be_visible()
    member.get_by_label("Your full name").fill("Mina Member")
    member.get_by_label("Choose a password").fill(PASSWORD)
    member.get_by_role("button", name="Join").click()
    expect(member.get_by_role("heading", name="Welcome, Mina Member")).to_be_visible()
    expect(member.get_by_text("Viewer")).to_be_visible()

    # A Viewer neither sees nor can open the admin pages.
    expect(member.get_by_role("link", name="Team", exact=True)).to_have_count(0)
    for path in ("/team", "/audit-log", "/companies"):
        member.goto(path)
        expect(member.get_by_role("heading", name="Welcome")).to_be_visible()

    admin.reload()
    admin.get_by_label("Role of Mina Member").select_option("marketing_manager")
    row = admin.get_by_role("row", name="Mina Member")
    expect(row.get_by_role("button", name="Reset link")).to_be_enabled()
    member.reload()
    expect(member.get_by_text("Marketing Manager")).to_be_visible()

    row.get_by_role("button", name="Reset link").click()
    link = admin.get_by_label(re.compile("Password reset link")).input_value()
    member.goto(link)
    member.get_by_label("New password").fill(NEW_PASSWORD)
    member.get_by_role("button", name="Save new password").click()
    expect(member.get_by_text("Your new password is saved.")).to_be_visible()
    member.get_by_role("link", name="Sign in").click()
    sign_in(member, "mina@example.com", NEW_PASSWORD)
    expect(member.get_by_role("heading", name="Welcome, Mina Member")).to_be_visible()

    row.get_by_role("button", name="Remove").click()
    row.get_by_role("button", name="No").click()  # nothing happens
    expect(row).to_be_visible()
    row.get_by_role("button", name="Remove").click()
    row.get_by_role("button", name="Yes").click()
    expect(row).to_have_count(0)
    member.reload()
    on_login_page(member)

    admin.get_by_role("link", name="Audit log").click()
    for text in ("Invited a team member", "Joined the team", "Removed a team member"):
        expect(admin.get_by_text(text)).to_be_visible()
    expect(admin.get_by_text("Viewer to Marketing Manager")).to_be_visible()


def test_open_invitation_can_be_cancelled(new_page):
    admin, guest = new_page(), new_page()
    register(admin, "Cancel Company", "cancel@example.com")
    admin.goto("/team")
    admin.get_by_label("Email").fill("guest@example.com")
    admin.get_by_role("button", name="Create link").click()
    link = admin.get_by_label("Invitation link for guest@example.com").input_value()

    admin.get_by_role("button", name="Cancel the invitation").click()
    expect(admin.get_by_text("Open invitations")).to_have_count(0)
    guest.goto(link)
    expect(guest.get_by_role("alert")).to_be_visible()


def test_change_password(new_page):
    page = new_page()
    register(page, "Password Company", "change@example.com")
    page.get_by_role("link", name="My account").click()
    page.get_by_label("New password").fill(NEW_PASSWORD)
    page.get_by_label("Current password").fill("not-the-password")
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_role("alert")).to_be_visible()

    page.get_by_label("Current password").fill(PASSWORD)
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_text("Password changed.")).to_be_visible()
    page.get_by_role("button", name="Sign out").click()
    sign_in(page, "change@example.com", NEW_PASSWORD)
    expect(page.get_by_role("heading", name="My account")).to_be_visible()


def test_super_admin_suspends_and_reopens(new_page, test_engine):
    with CompanySession(test_engine) as db:
        create_super_admin(db, "owner@example.com", "Omar Owner", PASSWORD)
    customer, owner = new_page(), new_page()
    register(customer, "Paused Company", "paused@example.com")

    owner.goto("/login")
    sign_in(owner, "owner@example.com")
    owner.get_by_role("link", name="Companies", exact=True).click()
    row = owner.get_by_role("row", name="Paused Company")
    row.get_by_role("button", name="Suspend").click()
    row.get_by_role("button", name="Yes").click()
    expect(row.get_by_role("cell", name="Suspended")).to_be_visible()

    customer.reload()
    on_login_page(customer)
    sign_in(customer, "paused@example.com")
    expect(customer.get_by_role("alert")).to_contain_text("suspended")

    row.get_by_role("button", name="Reopen").click()
    expect(row.get_by_role("cell", name="Active")).to_be_visible()
    sign_in(customer, "paused@example.com")
    expect(customer.get_by_role("heading", name="Welcome")).to_be_visible()


def test_pages_that_need_no_login(new_page):
    page = new_page()
    page.goto("/login")
    page.get_by_role("link", name="Forgot password?").click()
    expect(page.get_by_text("Ask your Company Admin")).to_be_visible()

    page.goto("/reset-password")
    expect(page.get_by_role("alert")).to_contain_text("not complete")
    page.goto("/reset-password#token=wrong")
    page.reload()
    page.get_by_label("New password").fill(NEW_PASSWORD)
    page.get_by_role("button", name="Save new password").click()
    expect(page.get_by_role("alert")).to_be_visible()

    page.goto("/no-such-page")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()

    page.goto("/status")
    expect(page.get_by_text("Backend connected")).to_be_visible()
    expect(page.get_by_text("MySQL connected")).to_be_visible()


def test_message_when_the_backend_is_off(new_page):
    page = new_page()
    page.route("**/api/**", lambda route: route.abort())
    page.goto("/")
    expect(page.get_by_role("alert")).to_contain_text("not answering")
    page.unroute("**/api/**")
    page.get_by_role("button", name="Try again").click()
    on_login_page(page)
