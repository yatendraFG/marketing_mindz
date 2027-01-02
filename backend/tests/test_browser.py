"""Uses the real pages in a real browser (Microsoft Edge, not visible).

Starts its own backend and frontend on other ports, with the test database.
"""

import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import insert, select, text, update

import manage
import worker
from app import business_flow, content_flow, publisher, research_flow, strategy_flow, topic_flow
from app.approved import approved_contents
from app.config import settings
from app.models import Base, Company, Metric, Post, PostMetric, utc_now
from app.tenancy import CompanySession

from tests.conftest import PASSWORD, TEST_DATABASE, migrate
from tests.test_worker import FILES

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
def site_storage(tmp_path_factory):
    """Where the test backend keeps uploaded files."""
    return tmp_path_factory.mktemp("storage")


@pytest.fixture(scope="module")
def site_env(site_storage):
    """The settings for the programs that the tests start."""
    return os.environ | {
        "DB_NAME": TEST_DATABASE,
        "FRONTEND_URL": SITE_URL,
        "STORAGE_DIR": str(site_storage),
        "BACKEND_URL": API_URL,
        "FRONTEND_PORT": SITE_URL.rsplit(":", 1)[1],
    }


@pytest.fixture(scope="module")
def site(test_engine, tmp_path_factory, site_env):
    node = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
    vite = [node, "node_modules/vite/bin/vite.js"]
    pages = str(tmp_path_factory.mktemp("pages"))
    subprocess.run(
        [*vite, "build", "--outDir", pages, "--logLevel", "warn"],
        cwd=FRONTEND,
        check=True,
    )
    uvicorn = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8001"]
    servers = []
    try:
        servers.append(subprocess.Popen(uvicorn, cwd=BACKEND, env=site_env))
        servers.append(
            subprocess.Popen(
                [*vite, "preview", "--outDir", pages], cwd=FRONTEND, env=site_env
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
            # Older versions of the tables cannot hold posts without a strategy.
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for table in Base.metadata.tables:
                connection.execute(text(f"TRUNCATE TABLE `{table}`"))
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            connection.commit()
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


def open_more(page):
    """Shows the whole menu, for the roles that have more than the main pages."""
    more = page.get_by_role("navigation").get_by_role("button", name="More")
    expect(page.get_by_role("navigation")).to_be_visible()
    if more.count() and more.get_attribute("aria-expanded") == "false":
        more.click()


def open_from_menu(page, name):
    link = page.get_by_role("navigation").get_by_role("link", name=name, exact=True)
    if not link.count():
        open_more(page)
    link.click()


def open_company_details(page):
    """On Home: what is filled in, and the overview of all areas."""
    page.get_by_text("More about your company").click()


def on_login_page(page):
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()


def test_register_sign_out_and_sign_in(new_page):
    page = new_page()
    register(page, "Flow Company", "flow@example.com")
    expect(page.get_by_role("button", name="Menu")).to_be_hidden()  # only on phones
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
    open_from_menu(admin, "Team")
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

    open_from_menu(admin, "Audit log")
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


def test_filling_in_the_business_profile(new_page):
    page, colleague = new_page(), new_page()
    register(page, "Profile Company", "profile@example.com")
    todo = page.get_by_role("region", name="Your company's information")
    open_company_details(page)
    expect(todo.get_by_role("listitem")).to_have_count(13)
    todo.get_by_role("link", name="Industry").click()

    identity = page.get_by_role("region", name="Identity")
    business = page.get_by_role("region", name="Business", exact=True)
    business.get_by_label("Industry").fill("Bakery")  # typed, but not saved yet
    identity.get_by_label("Website").fill("https://a:b@bakery.example")
    identity.get_by_role("button", name="Save").click()
    expect(identity.get_by_role("alert")).to_contain_text("Website: Please enter")
    identity.get_by_label("Website").fill("bakery.example")
    identity.get_by_label("About the company").fill("We bake.\nEvery day.")
    identity.get_by_role("button", name="Save").click()
    expect(identity.get_by_text("Saved")).to_be_visible()
    website = identity.get_by_label("Website")
    expect(website).to_have_value("https://bakery.example/")

    # Saving one part keeps what was typed in the other, and can follow it.
    expect(business.get_by_label("Industry")).to_have_value("Bakery")
    colleague.goto("/login")
    sign_in(colleague, "profile@example.com")
    open_from_menu(colleague, "Business profile")
    late = colleague.get_by_role("region", name="Business", exact=True)
    late.get_by_label("Industry").fill("Late change")
    business.get_by_role("button", name="Save").click()
    expect(business.get_by_text("Saved")).to_be_visible()
    late.get_by_role("button", name="Save").click()
    expect(late.get_by_role("alert")).to_contain_text("Someone else changed this")

    products = page.get_by_role("region", name="Products and services")
    products.get_by_role("button", name="Add product or service").click()
    products.get_by_label("Type").select_option("Service")
    products.get_by_label("Name").fill("Catering")
    products.get_by_role("button", name="Save").click()
    item = products.get_by_role("listitem")
    expect(item).to_contain_text("Catering (Service)")
    item.get_by_role("button", name="Edit").click()
    item.get_by_label("Name").fill("Nothing")
    item.get_by_role("button", name="Cancel").click()
    expect(item).to_contain_text("Catering (Service)")
    item.get_by_role("button", name="Edit").click()
    item.get_by_label("Description").fill("For offices")
    item.get_by_role("button", name="Save").click()
    expect(item.get_by_text("For offices")).to_be_visible()
    item.get_by_role("button", name="Remove").click()
    item.get_by_role("button", name="Yes").click()
    expect(products.get_by_text("Not filled in yet")).to_be_visible()

    open_from_menu(page, "Brand guidelines")
    page.get_by_label("Brand voice").fill("Warm")
    page.get_by_label("Preferred words").fill("fresh, local\nताज़ा, Fresh")
    page.get_by_label("Banned words").fill("LOCAL")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("alert")).to_contain_text("both preferred and banned")
    page.get_by_label("Banned words").fill("cheap")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved")).to_be_visible()
    expect(page.get_by_label("Preferred words")).to_have_value("fresh, local, ताज़ा")

    open_from_menu(page, "Company settings")
    page.get_by_label("Company name").fill("Better Bakery")
    page.get_by_label("Time zone").select_option("Asia/Dubai")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved")).to_be_visible()
    page.get_by_role("link", name="Home").click()
    expect(page.get_by_text("Better Bakery")).to_be_visible()
    open_company_details(page)
    # Still open: target market, category, the four lists, location, do and don't.
    expect(todo.get_by_role("listitem")).to_have_count(9)

    open_from_menu(page, "Audit log")
    log = page.get_by_role("row", name="Changed the business profile")
    expect(log.first).to_contain_text("Industry")
    expect(page.get_by_role("row", name="Changed the company settings")).to_be_visible()
    expect(page.get_by_role("row", name="Removed a product")).to_be_visible()


def test_super_admin_suspends_and_reopens(new_page, test_engine):
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@example.com", "Omar Owner", PASSWORD)
    customer, owner = new_page(), new_page()
    register(customer, "Paused Company", "paused@example.com")

    owner.goto("/login")
    sign_in(owner, "owner@example.com")
    open_from_menu(owner, "Companies")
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
    expect(page.get_by_label("Email")).to_have_count(0)  # no email is set up here

    asked = []

    def email_is_set_up(route):
        if route.request.method == "POST":
            asked.append(route.request.post_data_json)
            return route.fulfill(status=204)
        return route.fulfill(json={"by_email": True})

    page.route("**/api/auth/forgot-password", email_is_set_up)
    page.reload()
    page.get_by_label("Email").fill("someone@example.com")
    page.get_by_role("button", name="Send the link").click()
    expect(page.get_by_role("status")).to_contain_text("If someone@example.com has")
    assert asked == [{"email": "someone@example.com"}]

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


def test_warning_before_unsaved_text_is_lost(new_page):
    page = new_page()
    register(page, "Unsaved Company", "unsaved@example.com")
    open_from_menu(page, "Brand guidelines")
    voice = page.get_by_label("Brand voice")
    voice.fill("A long text")
    dialog = page.get_by_role("dialog")
    stay = dialog.get_by_role("button", name="Stay on this page")
    leave = dialog.get_by_role("button", name="Leave without saving")

    # Another page, the back button, the Escape key and signing out.
    open_from_menu(page, "Team")
    stay.click()
    page.evaluate("history.back()")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    page.get_by_role("button", name="Sign out").click()
    stay.click()
    expect(voice).to_have_value("A long text")

    # Closing or reloading the tab shows the browser's own question.
    questions = []
    page.once("dialog", lambda box: (questions.append(box.type), box.accept()))
    page.reload()
    assert questions == ["beforeunload"]
    expect(voice).to_have_value("")

    # After saving there is nothing to warn about.
    voice.fill("Saved text")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    open_from_menu(page, "Team")
    expect(page.get_by_role("heading", name="Team")).to_be_visible()

    open_from_menu(page, "Brand guidelines")
    voice.fill("Not wanted")
    open_from_menu(page, "Team")
    leave.click()
    expect(page.get_by_role("heading", name="Team")).to_be_visible()
    open_from_menu(page, "Brand guidelines")
    expect(voice).to_have_value("Saved text")
    voice.fill("Not wanted")
    page.get_by_role("button", name="Sign out").click()
    leave.click()
    on_login_page(page)


# The whole of Stage 1 in one story.

TEAM_ROLES = {
    "company_admin": "Company Admin",
    "marketing_manager": "Marketing Manager",
    "social_media_manager": "Social Media Manager",
    "viewer": "Viewer",
}

# Calls the API from inside the page, with the login cookie of that browser.
CALL = """async ([method, path, body]) => {
  const response = await fetch('/api' + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
  })
  return { status: response.status, text: await response.text() }
}"""


def call(page, method, path, body=None):
    return page.evaluate(CALL, [method, path, body])


def menu(page):
    open_more(page)
    return page.get_by_role("navigation").get_by_role("link").all_inner_texts()


@pytest.fixture
def run_command(test_engine, monkeypatch, capsys):
    """Runs manage.py like a person at the keyboard, on the test database."""
    monkeypatch.setattr(manage, "engine", test_engine)

    def run(*arguments, name="", passwords=()):
        answers = iter(passwords)
        monkeypatch.setattr("sys.argv", ["manage.py", *arguments])
        monkeypatch.setattr("builtins.input", lambda _: name)
        monkeypatch.setattr(getpass, "getpass", lambda _: next(answers))
        manage.main()
        return capsys.readouterr().out

    return run


def invite(admin, person, email, role):
    """The admin creates a link, and the invited person joins with it."""
    admin.goto("/team")
    admin.get_by_label("Email").fill(email)
    admin.get_by_label("Role", exact=True).select_option(role)
    admin.get_by_role("button", name="Create link").click()
    person.goto(admin.get_by_label(f"Invitation link for {email}").input_value())
    person.get_by_label("Your full name").fill(f"Test {TEAM_ROLES[role]}")
    person.get_by_label("Choose a password").fill(PASSWORD)
    person.get_by_role("button", name="Join").click()
    expect(person.get_by_role("heading", name="Welcome")).to_be_visible()


def test_stage_1_from_start_to_end(new_page, run_command):
    # 1. The Super Admin is created on this PC. Different passwords are refused.
    create = ("create-super-admin", "owner@platform.example")
    with pytest.raises(SystemExit, match="passwords are different"):
        run_command(*create, name="Omar Owner", passwords=[PASSWORD, "something-else"])
    output = run_command(*create, name="Omar Owner", passwords=[PASSWORD, PASSWORD])
    assert "Super Admin created" in output
    assert PASSWORD not in output

    # 2. Two companies register.
    alpha, beta = new_page(), new_page()
    register(alpha, "Alpha Foods", "admin@alpha.example")
    register(beta, "Beta Motors", "admin@beta.example")

    # 3. Alpha invites one person for every role.
    people = {}
    for role, label in TEAM_ROLES.items():
        people[role] = new_page()
        invite(alpha, people[role], f"{role}@alpha.example", role)
        expect(people[role].locator("dd").filter(has_text=label)).to_be_visible()
        pages = ["Home", "Find topics", "Create post", "My week", "Calendar", "Analytics"]
        pages += ["Accounts", "Business profile", "Brand guidelines", "Documents"]
        pages += ["Search", "Business reports", "Market research", "Competitors", "Strategy"]
        pages += ["Monthly plan", "Content", "Publishing"]
        if role == "viewer":
            pages.remove("Create post")
            pages.remove("My week")
        if role == "company_admin":
            pages += ["Team", "Audit log", "Company settings"]
        assert menu(people[role]) == pages

    # 4. The server refuses each role, not only the menu.
    for role, page in people.items():
        expected = 200 if role == "company_admin" else 403
        assert call(page, "GET", "/team")["status"] == expected
        assert call(page, "GET", "/audit-log")["status"] == expected
        assert call(page, "GET", "/companies")["status"] == 403

    # 5. Beta sees nothing of Alpha, and cannot reach it with Alpha's own ids.
    alpha.goto("/team")
    alpha.get_by_label("Email").fill("waiting@alpha.example")
    alpha.get_by_role("button", name="Create link").click()
    expect(alpha.get_by_text("waiting@alpha.example, Viewer")).to_be_visible()
    team = alpha.evaluate("fetch('/api/team').then((r) => r.json())")
    waiting = alpha.evaluate("fetch('/api/team/invitations').then((r) => r.json())")
    assert len(team) == 5 and len(waiting) == 1

    for path in ("/team", "/audit-log"):
        beta.goto(path)
        expect(beta.locator("tbody tr").first).to_be_visible()
        assert "alpha" not in beta.locator("body").inner_text().lower()
    for path in ("/team", "/team/invitations", "/audit-log"):
        assert "alpha" not in call(beta, "GET", path)["text"].lower()
    for member in team:
        path = f"/team/{member['id']}"
        assert call(beta, "PATCH", path, {"role": "viewer"})["status"] == 404
        assert call(beta, "DELETE", path)["status"] == 404
        assert call(beta, "POST", f"{path}/reset-link")["status"] == 404
    path = f"/team/invitations/{waiting[0]['id']}"
    assert call(beta, "DELETE", path)["status"] == 404
    after = alpha.evaluate("fetch('/api/team').then((r) => r.json())")
    assert after == team
    assert waiting == alpha.evaluate(
        "fetch('/api/team/invitations').then((r) => r.json())"
    )

    # 6. The Super Admin sees company names, but no private data.
    owner = new_page()
    owner.goto("/login")
    sign_in(owner, "owner@platform.example")
    expect(owner.get_by_role("heading", name="Welcome, Omar Owner")).to_be_visible()
    assert menu(owner) == ["Home", "Companies"]
    for path in ("/team", "/team/invitations", "/audit-log"):
        assert call(owner, "GET", path)["status"] == 403
    assert "@" not in call(owner, "GET", "/companies")["text"]

    # 7. Suspending Alpha locks out its whole team, and nobody at Beta.
    open_from_menu(owner, "Companies")
    row = owner.get_by_role("row", name="Alpha Foods")
    row.get_by_role("button", name="Suspend").click()
    row.get_by_role("button", name="Yes").click()
    expect(row.get_by_role("cell", name="Suspended")).to_be_visible()
    for page in people.values():
        page.reload()
        on_login_page(page)
    beta.goto("/")
    expect(beta.get_by_text("Beta Motors")).to_be_visible()
    row.get_by_role("button", name="Reopen").click()
    expect(row.get_by_role("cell", name="Active")).to_be_visible()

    # 8. A Company Admin who forgot the password gets a link from this PC.
    output = run_command("reset-link", "admin@alpha.example")
    link = re.search(r"/reset-password#token=\S+", output).group()
    alpha.goto("about:blank")
    alpha.goto(link)
    alpha.get_by_label("New password").fill(NEW_PASSWORD)
    alpha.get_by_role("button", name="Save new password").click()
    alpha.get_by_role("link", name="Sign in").click()
    sign_in(alpha, "admin@alpha.example")
    expect(alpha.get_by_role("alert")).to_be_visible()  # the old password is dead
    sign_in(alpha, "admin@alpha.example", NEW_PASSWORD)
    expect(alpha.get_by_text("Alpha Foods")).to_be_visible()

    # 9. The audit log tells the story, without passwords or links.
    alpha.goto("/audit-log")
    table = alpha.locator("table")
    for text in (
        "Company registered",
        "Invited a team member",
        "Joined the team",
        "Created a password reset link",
        "Set a new password with a link",
        "Wrong password",
        "Signed in",
    ):
        expect(table).to_contain_text(text)
    log = call(alpha, "GET", "/audit-log")["text"]
    for secret in (PASSWORD, NEW_PASSWORD, "token"):
        assert secret not in log


def fill_and_save(page, part, values):
    """Fills in one part of a page, by label, and saves it."""
    for label, value in values.items():
        part.get_by_label(label, exact=True).fill(value)
    part.get_by_role("button", name="Save").click()


def test_stage_2_from_start_to_end(new_page):
    # 1. Two companies. Nobody is forced to fill in the profile.
    admin, rival = new_page(), new_page()
    register(admin, "Gamma Bakery", "admin@gamma.example")
    register(rival, "Delta Motors", "admin@delta.example")
    todo = admin.get_by_role("region", name="Your company's information")
    open_company_details(admin)
    expect(todo.get_by_text("Needed before the AI can start")).to_be_visible()

    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@gamma.example", role)

    # 2. The Marketing Manager fills in everything.
    manager = people["marketing_manager"]
    open_from_menu(manager, "Business profile")
    identity = manager.get_by_role("region", name="Identity")
    about = {
        "About the company": "Gamma bakes bread.",
        "Website": "gamma.example",
        "Location": "Gamma Street, Pune",
    }
    fill_and_save(manager, identity, about)
    expect(identity.get_by_text("Saved")).to_be_visible()
    business = manager.get_by_role("region", name="Business", exact=True)
    values = {
        "Industry": "Gamma baking",
        "Business category": "Gamma artisans",
        "Target market": "Gamma families",
    }
    fill_and_save(manager, business, values)
    expect(business.get_by_text("Saved")).to_be_visible()
    for title, button, values in (
        ("Products and services", "Add product", {"Name": "Gamma bread"}),
        ("Audiences", "Add audience", {"Who are they?": "Gamma parents"}),
        ("Objectives", "Add objective", {"Business goal": "Gamma growth"}),
        ("Marketing goals", "Add marketing goal", {"Marketing goal": "Gamma reach"}),
    ):
        part = manager.get_by_role("region", name=title)
        part.get_by_role("button", name=button).click()
        fill_and_save(manager, part, values)
        expect(part.get_by_role("listitem")).to_contain_text("Gamma")

    # 3. The AI could start now, but the brand is still listed as a gap.
    manager.get_by_role("link", name="Home").click()
    open_company_details(manager)
    expect(manager.get_by_text("Makes the results better")).to_be_visible()
    expect(manager.get_by_text("Needed before the AI can start")).to_have_count(0)
    manager.get_by_role("link", name="Brand voice").click()
    brand = {
        "Brand voice": "Gamma warmth",
        "Do": "Say Gamma",
        "Don't": "Never shout",
        "Banned words": "cheap",
    }
    fill_and_save(manager, manager, brand)
    expect(manager.get_by_text("Saved", exact=True)).to_be_visible()

    # 4. The whole team sees that it is complete. Others can read, not change.
    for page in (admin, *people.values()):
        page.goto("/")
        open_company_details(page)
        expect(page.get_by_text("Everything is filled in.")).to_be_visible()
    for role in ("social_media_manager", "viewer"):
        page = people[role]
        for path, text in (("/profile", "Gamma parents"), ("/brand", "Gamma warmth")):
            page.goto(path)
            expect(page.get_by_text(text)).to_be_visible()
            main = page.get_by_role("main")
            expect(main.get_by_role("button")).to_have_count(0)
            expect(main.get_by_role("textbox")).to_have_count(0)
        change = {"about": "Changed", "version": 1}
        assert call(page, "PUT", "/profile", change)["status"] == 403
    for page in people.values():
        page.goto("/settings")  # only for the Company Admin
        expect(page.get_by_role("heading", name="Welcome")).to_be_visible()

    # 5. The other company sees nothing of it, and cannot change it.
    for path in ("/", "/profile", "/brand", "/settings", "/audit-log"):
        rival.goto(path)
        rival.wait_for_load_state("networkidle")
        assert "gamma" not in rival.locator("body").inner_text().lower(), path
        for box in rival.get_by_role("textbox").all():
            assert "gamma" not in box.input_value().lower(), path
    lists = [f"/profile/{name}" for name in ("products", "audiences", "objectives", "marketing_goals")]
    for path in ("/profile", "/brand", "/company", "/profile/missing", *lists):
        assert "gamma" not in call(rival, "GET", path)["text"].lower()
    for path in lists:
        item = json.loads(call(admin, "GET", path)["text"])[0]
        url = f"{path}/{item['id']}"
        assert call(rival, "PUT", url, item)["status"] == 404
        assert call(rival, "DELETE", f"{url}?version=1")["status"] == 404
        assert json.loads(call(admin, "GET", path)["text"]) == [item]

    # 6. The audit log says who changed which part, without the text itself.
    admin.goto("/audit-log")
    row = admin.get_by_role("row", name="Changed the business profile").first
    expect(row).to_contain_text("Test Marketing Manager")
    expect(row).to_contain_text("Industry, Business category, Target market")
    log = call(admin, "GET", "/audit-log")["text"]
    for text in ("Gamma warmth", "Gamma parents", "Gamma bakes"):
        assert text not in log


def test_documents_website_and_search(
    new_page, test_engine, site_storage, tmp_path, monkeypatch
):
    admin, viewer = new_page(), new_page()
    register(admin, "Paper Bakery", "admin@paper.example")
    invite(admin, viewer, "viewer@paper.example", "viewer")

    # The worker runs here, on the test database, whenever the test wants it.
    monkeypatch.setattr(settings, "storage_dir", site_storage)
    monkeypatch.setattr(worker, "engine", test_engine)
    pages = [
        {"location": "https://paper.example/", "text": "We deliver by bicycle."},
        {"location": "https://paper.example/jobs", "text": "We are hiring a baker."},
    ]
    monkeypatch.setattr(worker, "read_website", lambda url, *_, **__: {"sections": pages})

    # 1. Several files at once. A wrong one does not stop the others.
    open_from_menu(admin, "Documents")
    expect(admin.get_by_text("No documents yet")).to_be_visible()
    refunds = tmp_path / "Refunds & more #1.txt"
    text = "Customers get their money back within 14 days."
    refunds.write_text(text)
    picture = tmp_path / "cat.png"
    picture.write_bytes(b"x")
    fake = tmp_path / "fake.pdf"
    fake.write_bytes(b"not a pdf")
    empty = tmp_path / "blank.txt"
    empty.write_text("   ")
    admin.get_by_label("Add documents").set_input_files(
        [picture, fake, refunds, empty]
    )
    alerts = admin.get_by_role("alert")
    expect(alerts).to_have_count(2)
    expect(alerts.nth(0)).to_contain_text("cat.png: This type of file")
    expect(alerts.nth(1)).to_contain_text("fake.pdf: This is not a valid .pdf")
    row = admin.get_by_role("row", name="Refunds & more #1.txt")
    expect(row).to_contain_text("Waiting to be read")

    # 2. The page follows the worker by itself.
    worker.do_waiting_work()
    expect(row).to_contain_text("Ready")
    blank = admin.get_by_role("row", name="blank.txt")
    expect(blank).to_contain_text("No text was found")
    with admin.expect_download() as download:
        row.get_by_role("link", name="Download").click()
    assert download.value.suggested_filename == refunds.name
    assert Path(download.value.path()).read_text() == text
    blank.get_by_role("button", name="Remove").click()
    blank.get_by_role("button", name="Yes").click()
    expect(blank).to_have_count(0)

    # 3. The website comes from the business profile.
    website = admin.get_by_role("region", name="Website")
    expect(website.get_by_role("button")).to_have_count(0)
    website.get_by_role("link", name="business profile").click()
    identity = admin.get_by_role("region", name="Identity")
    fill_and_save(admin, identity, {"Website": "paper.example"})
    expect(identity.get_by_text("Saved")).to_be_visible()
    open_from_menu(admin, "Documents")
    website.get_by_role("button", name="Read website").click()
    expect(website).to_contain_text("Waiting to be read")
    expect(website.get_by_role("button", name="Read again")).to_be_disabled()
    worker.do_waiting_work()
    expect(website).to_contain_text("Ready")
    expect(website.get_by_role("button", name="Read again")).to_be_enabled()

    # Find topics reads it too, and a page or heading becomes a post.
    long = "We bring fresh bread to your door, on every day of the week."
    pages += [
        {
            "location": "https://paper.example/blog/bike",
            "text": f"Why we use bicycles | Paper Bakery\n{long}\nIs it still warm?\n{long}",
        }
    ]
    open_from_menu(admin, "Find topics")
    own = admin.get_by_role("region", name="From your website")
    own.get_by_role("button", name="Read my website again").click()
    expect(own).to_contain_text("Reading your website")
    worker.do_waiting_work()
    topics = own.get_by_role("list", name="Topics from your website")
    expect(topics.get_by_role("listitem")).to_have_count(2)
    expect(topics.get_by_role("listitem").first).to_contain_text("Why we use bicycles")
    topics.get_by_role("button", name="Create post about “Is it still warm?”").click()
    expect(admin.get_by_role("textbox", name="Title")).to_have_value("Is it still warm?")
    expect(admin.get_by_label("Text", exact=True)).to_have_value(re.compile(long))
    open_from_menu(admin, "Documents")

    # 4. Everyone can search, and sees the source.
    open_from_menu(viewer, "Search")

    def ask(question):
        viewer.get_by_label("Question").fill(question)
        viewer.get_by_role("button", name="Search").click()

    results = viewer.get_by_role("list", name="Results").get_by_role("listitem")
    ask("Can I get a refund?")
    # The first search also loads the model.
    expect(results.first).to_contain_text(text, timeout=60_000)
    expect(results.first).to_contain_text("Refunds & more #1.txt")
    ask("job vacancies")
    expect(results.first).to_contain_text("hiring a baker")
    source = results.first.get_by_role("link", name="https://paper.example/jobs")
    expect(source).to_have_attribute("target", "_blank")
    ask("quantum physics lecture")
    expect(viewer.get_by_text("Nothing fits this question")).to_be_visible()

    # 5. A section that is switched off is not found any more.
    website.get_by_role("link", name="View text").click()
    section = admin.get_by_role("listitem").filter(has_text="hiring a baker")
    section.get_by_role("button", name="Do not use").click()
    expect(section).to_contain_text("(not used)")
    viewer.reload()
    ask("job vacancies")
    expect(viewer.get_by_text("Nothing fits this question")).to_be_visible()
    section.get_by_role("button", name="Use again").click()
    expect(section).not_to_contain_text("(not used)")

    # 6. A Viewer can read everything, and change nothing.
    open_from_menu(viewer, "Documents")
    expect(viewer.get_by_role("link", name="Download")).to_be_visible()
    main = viewer.get_by_role("main")
    expect(main.get_by_role("button")).to_have_count(0)
    expect(viewer.get_by_label("Add documents")).to_have_count(0)
    row = viewer.get_by_role("row", name="Refunds & more #1.txt")
    row.get_by_role("link", name="View text").click()
    expect(viewer.get_by_text(text)).to_be_visible()
    expect(main.get_by_role("button")).to_have_count(0)
    viewer.goto("/documents/999999")
    expect(viewer.get_by_role("alert")).to_contain_text("Document not found")

    # 7. The audit log names the documents.
    open_from_menu(admin, "Audit log")
    for action, details in (
        ("Uploaded a document", "Refunds & more #1.txt"),
        ("Removed a document", "blank.txt"),
        ("Asked to read the website", "paper.example"),
        ("Switched off a section", "paper.example, section 2"),
    ):
        entry = admin.get_by_role("row", name=action).filter(has_text=details)
        expect(entry.first).to_be_visible()


def test_long_documents_come_in_parts(new_page):
    page = new_page()
    register(page, "Long Company", "long@example.com")
    sections = [
        {"id": n, "position": n, "location": None, "text": f"Text {n}.", "is_used": True}
        for n in range(1, 61)
    ]

    def answer(route):
        after = int(re.search(r"after=(\d+)|$", route.request.url).group(1) or 0)
        route.fulfill(json=sections[after : after + 50])

    document = {"id": 7, "name": "Long.pdf", "kind": "pdf", "status": "ready"}
    page.route("**/api/documents", lambda route: route.fulfill(json=[document]))
    page.route("**/api/documents/7/sections*", answer)
    page.goto("/documents/7")
    items = page.get_by_role("main").get_by_role("listitem")
    expect(items).to_have_count(50)
    page.get_by_role("button", name="Show more").click()
    expect(items).to_have_count(60)
    expect(page.get_by_role("button", name="Show more")).to_have_count(0)


@pytest.fixture
def start_worker(site_env):
    """Starts the real worker program, like in the third terminal."""
    workers = []

    def start():
        workers.append(
            subprocess.Popen([sys.executable, "worker.py"], cwd=BACKEND, env=site_env)
        )
        return workers[-1]

    yield start
    for program in workers:
        program.terminate()
        program.wait(10)


def ask(page, question):
    page.goto("/search")
    page.get_by_label("Question").fill(question)
    page.get_by_role("button", name="Search").click()
    # The first search also loads the model.
    expect(page.get_by_text("Searching…")).to_have_count(0, timeout=60_000)
    return page.get_by_role("main")


def test_stage_3_from_start_to_end(
    new_page, test_engine, site_storage, tmp_path, start_worker
):
    # 1. Two companies. The first has one person for every role.
    admin, rival, owner = new_page(), new_page(), new_page()
    register(admin, "Epsilon Bakery", "admin@epsilon.example")
    register(rival, "Zeta Motors", "admin@zeta.example")
    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@epsilon.example", role)
    manager = people["marketing_manager"]
    old_files = set(site_storage.rglob("*"))

    # 2. The Marketing Manager uploads every kind of file, the rival one.
    files = []
    for kind in ("pdf", "docx", "xlsx", "pptx", "csv", "json", "md"):
        files.append(tmp_path / f"epsilon.{kind}")
        files[-1].write_bytes(FILES[kind][0])
    refunds = tmp_path / "epsilon refunds.txt"
    refunds.write_text("Epsilon gives customers their money back within 14 days.")
    theirs = tmp_path / "zeta.txt"
    theirs.write_text("Zeta gives customers their money back within 90 days.")
    open_from_menu(manager, "Documents")
    manager.get_by_label("Add documents").set_input_files([*files, refunds])
    rows = manager.locator("tbody tr")
    expect(rows).to_have_count(8)
    open_from_menu(rival, "Documents")
    rival.get_by_label("Add documents").set_input_files(theirs)

    # 3. The website is an address of this PC, which must not be opened.
    profile = json.loads(call(manager, "GET", "/profile")["text"])
    change = profile | {"website": "http://127.0.0.1"}
    assert call(manager, "PUT", "/profile", change)["status"] == 200
    manager.reload()
    website = manager.get_by_role("region", name="Website")
    website.get_by_role("button", name="Read website").click()
    expect(website).to_contain_text("Waiting to be read")

    # 4. Everything waits until the worker is started, and is then read.
    expect(rows.filter(has_text="Waiting to be read")).to_have_count(8)
    start_worker()
    ready = rows.filter(has_text="Ready")
    expect(ready).to_have_count(8, timeout=90_000)
    expect(website).to_contain_text("not a public website", timeout=30_000)
    expect(rival.locator("tbody tr")).to_contain_text("Ready", timeout=30_000)

    # 5. Each company finds only its own answer to the same question.
    question = "Can I get a refund?"
    for page in (admin, *people.values()):
        found = ask(page, question)
        expect(found.get_by_text("within 14 days")).to_be_visible()
        expect(found.get_by_text("Zeta")).to_have_count(0)
    found = ask(rival, question)
    expect(found.get_by_text("within 90 days")).to_be_visible()
    expect(found.get_by_text("Epsilon")).to_have_count(0)

    # 6. The rival reaches nothing, even with the right ids.
    documents = json.loads(call(admin, "GET", "/documents")["text"])
    assert len(documents) == 9  # with the website
    for document in documents:
        path = f"/documents/{document['id']}"
        text = call(admin, "GET", f"{path}/sections")["text"]
        for section in json.loads(text):
            url, off = f"{path}/sections/{section['id']}", {"is_used": False}
            assert call(rival, "PATCH", url, off)["status"] == 404
        for method, url in (
            ("GET", f"{path}/file"),
            ("GET", f"{path}/sections"),
            ("DELETE", path),
        ):
            assert call(rival, method, url)["status"] == 404
        assert call(admin, "GET", f"{path}/sections")["text"] == text
    for path in ("/documents", "/audit-log"):
        rival.goto(path)
        expect(rival.locator("tbody tr").first).to_be_visible()
        assert "epsilon" not in rival.locator("body").inner_text().lower()

    # 7. Others at the company can read, but the server refuses changes.
    path = f"/documents/{documents[0]['id']}"
    for role in ("social_media_manager", "viewer"):
        page = people[role]
        assert call(page, "GET", "/documents")["status"] == 200
        assert call(page, "DELETE", path)["status"] == 403
        assert call(page, "POST", "/documents?name=a.txt", "x")["status"] == 403
        assert call(page, "POST", "/knowledge/website")["status"] == 403

    # 8. The Super Admin has no access to documents at all.
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage3.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage3.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    for method, url, body in (
        ("GET", "/documents", None),
        ("GET", f"{path}/sections", None),
        ("POST", "/knowledge/search", {"question": question}),
    ):
        assert call(owner, method, url, body)["status"] == 403

    # 9. A removed document is gone: from the list, the search and the disk.
    manager.goto("/documents")
    row = rows.filter(has_text="epsilon refunds.txt")
    row.get_by_role("button", name="Remove").click()
    row.get_by_role("button", name="Yes").click()
    expect(rows).to_have_count(7)
    found = ask(admin, question)
    expect(found.get_by_text("within 14 days")).to_have_count(0)
    expect(ask(rival, question).get_by_text("within 90 days")).to_be_visible()
    files = [path for path in set(site_storage.rglob("*")) - old_files if path.is_file()]
    assert len(files) == 7 + 1  # and the one of the rival
    assert not any(b"Epsilon gives" in file.read_bytes() for file in files)

    # 10. The audit log keeps the names, but no text and no questions.
    log = call(admin, "GET", "/audit-log")["text"]
    assert "document_removed" in log and "epsilon refunds.txt" in log
    for text in ("money back", "refund?"):
        assert text not in log


PROFILE = {
    "about": "We bake.",
    "industry": "Baking",
    "target_market": "Pune",
    "version": 0,
}


def fill_in_profile(page):
    """Everything that research needs."""
    for method, path, body in (
        ("PUT", "/profile", PROFILE),
        ("POST", "/profile/products", {"kind": "product", "name": "Bread"}),
        ("POST", "/profile/audiences", {"name": "Parents"}),
        ("POST", "/profile/objectives", {"description": "Grow"}),
    ):
        assert call(page, method, path, body)["status"] in (200, 201)


@pytest.fixture
def work(test_engine, monkeypatch):
    """Runs the worker in this program, on the test database."""
    monkeypatch.setattr(worker, "engine", test_engine)
    monkeypatch.setattr(
        worker, "run_research", lambda *ids: research_flow.answer(test_engine, *ids)
    )
    monkeypatch.setattr(
        worker, "run_strategy", lambda *ids: strategy_flow.answer(test_engine, *ids)
    )
    monkeypatch.setattr(
        worker, "run_report", lambda *ids: business_flow.answer(test_engine, *ids)
    )
    monkeypatch.setattr(
        worker, "run_topics", lambda *args: topic_flow.answer(test_engine, *args)
    )
    monkeypatch.setattr(
        worker, "run_content", lambda *args: content_flow.answer(test_engine, *args)
    )
    pages = [{"location": "https://delta.example/", "text": "Cheap bread"}]
    monkeypatch.setattr(worker, "read_website", lambda *_, **__: {"sections": pages})
    return worker.do_waiting_work


def test_market_research(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Market Bakery", "admin@market.example")
    open_company_details(admin)
    expect(admin.get_by_role("img", name="0 of 13 filled in")).to_be_visible()
    invite(admin, viewer, "viewer@market.example", "viewer")

    # 1. It cannot start before the profile is complete.
    open_from_menu(admin, "Market research")
    start = admin.get_by_role("button", name="Start research")
    expect(admin.get_by_text("Research needs a complete")).to_contain_text("Industry")
    expect(start).to_be_disabled()
    fill_in_profile(admin)
    admin.reload()
    expect(admin.get_by_text("No research yet")).to_be_visible()

    # 2. The page follows the worker by itself.
    admin.get_by_label("Period").select_option("Weekly")
    start.click()
    expect(admin.get_by_text("Waiting to start")).to_be_visible()
    expect(start).to_be_disabled()
    work()
    findings = admin.get_by_role("region", name="Findings")
    expect(findings.get_by_role("heading", level=2)).to_contain_text("Weekly")
    expect(findings).to_contain_text("These findings are not real.")
    expect(findings).to_contain_text("Would make the results better: Business category")
    expect(findings.get_by_role("listitem")).to_have_count(6)
    expect(findings.get_by_text("No real source")).to_have_count(6)
    expect(start).to_be_enabled()

    # 3. A wrong finding is switched off, and stays off.
    news = findings.get_by_role("region", name="News")
    news.get_by_role("button", name="Do not use").click()
    expect(news.get_by_text("(not used)")).to_be_visible()
    admin.reload()
    expect(news.get_by_role("button", name="Use again")).to_be_visible()

    # 4. Older research is kept.
    admin.get_by_label("Period").select_option("Quarterly")
    start.click()
    expect(admin.get_by_text("Waiting to start").first).to_be_visible()
    work()
    title = findings.get_by_role("heading", level=2)
    expect(title).to_contain_text("Quarterly")
    history = admin.get_by_role("region", name="History")
    history.get_by_role("link", name="Weekly").click()
    expect(title).to_contain_text("Weekly")
    expect(news.get_by_text("(not used)")).to_be_visible()

    # 5. A Viewer reads everything and changes nothing.
    open_from_menu(viewer, "Market research")
    seen = viewer.get_by_role("region", name="Findings")
    expect(seen.get_by_role("listitem")).to_have_count(6)
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    admin.goto("/audit-log")
    row = admin.get_by_role("row", name="Asked for market research").first
    expect(row).to_contain_text("Quarterly")


def add_numbers(page, file):
    """Three complete months until now, and a running one."""
    now = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    months = [now.replace(day=1)]
    while len(months) < 4:
        months.append((months[-1] - timedelta(days=1)).replace(day=1))
    values = zip(months, (70, 1250, 1000, 800), strict=True)
    rows = [f"{month},Bread,{value},{value / 100}\n" for month, value in values]
    table = "Month,Product,Sales,Average price\n" + "".join(rows)
    page.goto("/business")
    page.get_by_label("A table with numbers").set_input_files(
        file | {"buffer": table.encode()}
    )
    page.get_by_role("button", name="Add these numbers").click()
    expect(page.get_by_text("Added Average price, Sales.")).to_be_visible()


def test_choosing_a_real_account(new_page):
    """With made-up answers, because tests never ask Buffer."""
    page = new_page()
    register(page, "Real Bakery", "admin@real.example")
    row = {"platform": "facebook", "can_be_real": True, "version": 0}
    empty = {"name": None, "is_mock": False, "is_connected": False, "scheduled_posts": 0}
    mock = empty | {"platform": "x", "can_be_real": False, "version": 0}
    personal = {"id": "2", "name": "Asha", "kind": "Group", "problem": "Use a Page."}
    bakery = {"id": "1", "name": "Real Page", "kind": "Page", "problem": None}
    found, sent = [personal], []

    def connect(route):
        sent.append(route.request.post_data_json)
        done = {"name": "Real Page", "is_connected": True, "connected_by": "Asha"}
        row.update(done | {"connected_at": "2027-01-01T10:00:00Z", "version": 1})
        route.fulfill(json=[row, mock])

    row |= empty
    page.route("**/api/accounts", lambda route: route.fulfill(json=[row, mock]))
    page.route(
        "**/api/accounts/facebook/channels", lambda route: route.fulfill(json=found)
    )
    page.route("**/api/accounts/facebook/connect", connect)
    sign_in = {"state": "signed_out", "signed_in_by": None, "signed_in_at": None}
    page.route("**/api/accounts/buffer", lambda route: route.fulfill(json=sign_in))
    page.route(
        "**/api/accounts/buffer/sign-in",
        lambda route: route.fulfill(json={"url": f"{SITE_URL}/accounts?buffer=done"}),
    )
    page.goto("/accounts")
    expect(page.get_by_text("never sees your password")).to_be_visible()
    # Without our app at Meta, the page says so and the button does nothing.
    direct = page.get_by_role("region", name="Your Facebook")
    expect(direct).to_contain_text("not switched on yet")
    expect(direct.get_by_role("button", name="Connect Facebook")).to_be_disabled()
    facebook = page.get_by_role("listitem", name="Facebook")
    expect(facebook).to_contain_text("Sign in to Buffer first")
    expect(facebook.get_by_role("button", name="Connect")).to_have_count(0)
    sign_in |= {"state": "signed_in", "signed_in_by": "Asha"}
    sign_in["signed_in_at"] = "2027-01-01T10:00:00Z"
    page.get_by_role("button", name="Sign in to Buffer").click()
    box = page.get_by_role("region", name="Buffer")
    expect(box).to_contain_text("You are signed in to Buffer")
    expect(box).to_contain_text("Signed in by Asha")
    facebook.get_by_role("button", name="Connect").click()
    expect(facebook).to_contain_text("Asha (Group): Use a Page.")
    expect(facebook.get_by_role("link", name="Open Buffer")).to_be_visible()
    facebook.get_by_role("button", name="Cancel").click()
    found.append(bakery)
    facebook.get_by_role("button", name="Connect").click()
    facebook.get_by_label("Your Facebook account").select_option("Real Page (Page)")
    facebook.get_by_role("button", name="Save").click()
    expect(facebook.get_by_role("status")).to_contain_text("Connected Real")
    expect(facebook.get_by_role("status")).not_to_contain_text("Mock")
    # A mock from before is replaced with one button.
    row["is_mock"] = True
    page.reload()
    expect(facebook).to_contain_text("nothing is posted on Facebook")
    row["is_mock"] = False
    facebook.get_by_role("button", name="Connect real account").click()
    facebook.get_by_role("button", name="Save").click()
    expect(facebook.get_by_role("status")).to_contain_text("Connected Real")
    assert sent.pop() == {"channel_id": "1"}
    assert sent == [{"channel_id": "1"}]
    page.set_viewport_size({"width": 360, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_connecting_facebook_without_buffer(new_page):
    """With made-up answers, because tests never ask Facebook."""
    page = new_page()
    register(page, "Direct Bakery", "admin@direct.example")
    empty = {"name": None, "is_mock": False, "is_connected": False, "scheduled_posts": 0}
    row = empty | {"platform": "facebook", "can_be_real": True, "version": 0}
    bakery = {"id": "meta:1", "name": "Real Page", "kind": "Page", "problem": None}
    status = {"state": "signed_out", "is_live": False}
    status |= {"signed_in_by": None, "signed_in_at": None}
    found, results = [], iter(["incomplete", "done"])

    def sign_in(route):
        result = next(results)
        if result == "done":
            status.update(state="signed_in", signed_in_by="Asha")
            status["signed_in_at"] = "2027-01-01T10:00:00Z"
        route.fulfill(json={"url": f"{SITE_URL}/accounts?facebook={result}"})

    def connect(route):
        assert route.request.post_data_json == {"channel_id": "meta:1"}
        done = {"name": "Real Page", "is_connected": True, "connected_by": "Asha"}
        row.update(done | {"connected_at": "2027-01-01T10:00:00Z", "version": 1})
        route.fulfill(json=[row])

    off = {"state": "not_offered", "signed_in_by": None, "signed_in_at": None}
    page.route("**/api/accounts", lambda route: route.fulfill(json=[row]))
    page.route("**/api/accounts/buffer", lambda route: route.fulfill(json=off))
    page.route("**/api/accounts/meta", lambda route: route.fulfill(json=status))
    page.route("**/api/accounts/meta/sign-in", sign_in)
    page.route(
        "**/api/accounts/facebook/channels", lambda route: route.fulfill(json=found)
    )
    page.route("**/api/accounts/facebook/connect", connect)
    page.goto("/accounts")
    box = page.get_by_role("region", name="Your Facebook")
    facebook = page.get_by_role("listitem", name="Facebook")
    expect(box).to_contain_text("only they can see the posts")
    expect(facebook).to_contain_text("above first")
    expect(page.get_by_role("region", name="Buffer")).to_have_count(0)
    box.get_by_role("button", name="Connect Facebook").click()
    expect(box).to_contain_text("did not give all permissions")
    box.get_by_role("button", name="Connect Facebook").click()
    # Back from Facebook, the list of Pages is open at once.
    expect(box).to_contain_text("Now choose your Page")
    expect(facebook).to_contain_text("Facebook showed no Page")
    expect(facebook.get_by_role("link", name="Open Buffer")).to_have_count(0)
    found.append(bakery)
    page.reload()
    facebook.get_by_label("Your Facebook account").select_option("Real Page (Page)")
    facebook.get_by_role("button", name="Save").click()
    expect(facebook.get_by_role("status")).to_contain_text("Connected Real")
    status["state"] = "ended"
    page.goto("/accounts")
    expect(box).to_contain_text("planned posts will fail")
    page.set_viewport_size({"width": 360, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_business_reports(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Report Bakery", "admin@report.example")
    invite(admin, viewer, "viewer@report.example", "viewer")

    # 1. Nothing is made up when there are no numbers.
    open_from_menu(admin, "Business reports")
    expect(admin.get_by_text("There are no numbers yet")).to_be_visible()
    write = admin.get_by_role("button", name="Write a monthly report")
    expect(write).to_be_disabled()
    wrong = {"name": "a.csv", "mimeType": "", "buffer": b"Name,City\nAsha,Pune\n"}
    chosen = admin.get_by_label("A table with numbers")
    chosen.set_input_files(wrong)
    expect(admin.get_by_role("alert")).to_contain_text("No column with dates")
    admin.get_by_role("button", name="Choose another file").click()

    # 2. The preview guesses what the columns mean, and a person decides.
    table = b"Day,Cost\n01/02/2026,5\n02/02/2026,6\n"
    chosen.set_input_files({"name": "b.csv", "mimeType": "", "buffer": table})
    expect(admin.get_by_label("How are the dates written?")).to_have_value("true")
    expect(admin.get_by_label("Good news")).to_have_value("less")
    admin.get_by_role("checkbox").uncheck()
    admin.get_by_role("button", name="Add these numbers").click()
    expect(admin.get_by_role("alert")).to_contain_text("at least one number")
    admin.get_by_role("button", name="Cancel").click()

    # 3. Numbers, with a chart and a table.
    add_numbers(admin, {"name": "sales.csv", "mimeType": ""})
    sales = admin.get_by_role("region", name="Sales")
    expect(sales.locator(".numbers strong")).to_have_text("1,250")
    expect(sales).to_contain_text("Up 25%")
    expect(sales).to_contain_text("Up 2 months in a row.")
    expect(sales.locator(".chart")).to_contain_text("70 (not complete)")
    sales.locator(".columns > span").first.hover()
    expect(sales.locator(".chart > p").first).to_contain_text("800")
    sales.get_by_text("Show as a table").click()
    expect(sales.get_by_role("row")).to_have_count(5)
    price = admin.get_by_role("region", name="Average price")
    expect(price.locator(".numbers strong")).to_have_text("12.5")
    with admin.expect_download() as file:
        admin.get_by_role("link", name="Download as Excel").click()
    assert file.value.suggested_filename.endswith(".xlsx")

    # 4. Monthly numbers cannot tell about weeks, and the page says so.
    admin.get_by_label("Period", exact=True).select_option("Weekly")
    expect(sales).to_contain_text("so there is no view for each week")
    expect(sales.locator(".columns")).to_have_count(0)
    admin.get_by_label("Period", exact=True).select_option("Monthly")

    # 5. The report, as a sample and as a Word file.
    fill_in_profile(admin)
    admin.reload()
    write.click()
    expect(admin.get_by_text("Waiting to start")).to_be_visible()
    work()
    report = admin.get_by_role("region", name="Report")
    expect(report).to_contain_text("These texts are not real.")
    # Without research, nothing is said about competitors and events.
    expect(report.get_by_role("listitem")).to_have_count(5)
    expect(report.get_by_text("Nothing found in the")).to_have_count(2)
    expect(report).to_contain_text("Based on: Your numbers")
    with admin.expect_download() as file:
        admin.get_by_role("link", name="Download as Word").click()
    assert file.value.suggested_filename.endswith(".docx")

    # 6. A Viewer reads everything and changes nothing.
    open_from_menu(viewer, "Business reports")
    expect(viewer.get_by_role("region", name="Sales")).to_contain_text("Up 25%")
    expect(viewer.get_by_role("region", name="Your tables")).to_contain_text("sales.csv")
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)

    # 7. Removing the table removes its numbers.
    tables = admin.get_by_role("region", name="Your tables")
    tables.get_by_role("button", name="Remove").click()
    tables.get_by_role("button", name="Yes").click()
    expect(admin.get_by_text("There are no numbers yet")).to_be_visible()


def test_real_findings_show_their_source(new_page):
    page = new_page()
    register(page, "Source Bakery", "admin@source.example")
    run = {
        "id": 5,
        "period": "month",
        "status": "ready",
        "error": None,
        "gaps": [],
        "model": "real",
        "is_sample": False,
        "created_at": "2026-12-01T10:00:00Z",
        "finished_at": "2026-12-01T10:01:00Z",
        "requested_by": "Asha",
    }
    finding = {
        "id": 1,
        "category": "news",
        "title": "Flour is cheaper",
        "summary": "S",
        "relevance": "R",
        "source_name": "Bread Times",
        "source_url": "https://news.example/flour",
        "published_on": "2026-11-20",
        "is_used": True,
    }
    page.route("**/api/research/market*", lambda route: route.fulfill(json=[run]))
    page.route(
        "**/api/research/runs/5",
        lambda route: route.fulfill(json=run | {"findings": [finding]}),
    )
    open_from_menu(page, "Market research")
    link = page.get_by_role("link", name="Bread Times")
    expect(link).to_have_attribute("href", "https://news.example/flour")
    findings = page.get_by_role("region", name="Findings")
    expect(findings).to_contain_text("2026")
    expect(findings.get_by_text("Sample")).to_have_count(0)


def test_competitors(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Rival Bakery", "admin@rivalry.example")
    invite(admin, viewer, "viewer@rivalry.example", "viewer")
    fill_in_profile(admin)

    # 1. Add and change a real one.
    open_from_menu(admin, "Competitors")
    mine = admin.get_by_role("region", name="Your competitors")
    mine.get_by_role("button", name="Add competitor").click()
    fill_and_save(admin, mine, {"Name": "Delta Bread", "Website": "delta.example"})
    item = mine.get_by_role("listitem")
    expect(item).to_contain_text("https://delta.example/")
    item.get_by_role("button", name="Edit").click()
    fill_and_save(admin, item, {"Notes": "Cheaper than us"})
    expect(item.get_by_text("Cheaper than us")).to_be_visible()

    # 2. Suggestions appear by themselves, clearly marked. A person decides.
    ideas = admin.get_by_role("region", name="Suggestions")
    ideas.get_by_role("button", name="Suggest competitors").click()
    expect(ideas.get_by_text("Waiting to start")).to_be_visible()
    work()
    expect(ideas.get_by_role("listitem")).to_have_count(3)
    expect(ideas.get_by_text("Sample", exact=True)).to_have_count(3)
    for name, button in (("A", "Reject"), ("B", "Confirm")):
        idea = ideas.get_by_role("listitem").filter(
            has_text=f"Sample competitor {name}"
        )
        idea.get_by_role("button", name=button).click()
        expect(idea).to_have_count(0)
    sample = mine.get_by_role("listitem").filter(has_text="Sample competitor B")
    expect(sample.get_by_role("button", name="Remove")).to_be_visible()
    expect(sample.get_by_role("button", name="Edit")).to_have_count(0)

    # 3. Research about one of them, with the text of their website.
    mine.get_by_role("link", name="Delta Bread").click()
    admin.get_by_role("button", name="Start research").click()
    expect(admin.get_by_text("Waiting to start")).to_be_visible()
    work()
    findings = admin.get_by_role("region", name="Findings")
    expect(findings.get_by_role("listitem")).to_have_count(8)
    expect(findings).to_contain_text("New launches")
    website = admin.get_by_role("region", name="Text from their website")
    website.get_by_role("button", name="Show text").click()
    expect(website.get_by_text("Cheap bread")).to_be_visible()
    expect(website.get_by_role("button", name="Show more")).to_have_count(0)

    # 4. A Viewer reads. Another company sees nothing.
    address = admin.url
    open_from_menu(viewer, "Competitors")
    main = viewer.get_by_role("main")
    expect(main.get_by_role("listitem")).to_have_count(3)
    expect(main.get_by_role("button")).to_have_count(0)
    main.get_by_role("link", name="Delta Bread").click()
    seen = viewer.get_by_role("region", name="Findings")
    expect(seen.get_by_role("listitem")).to_have_count(8)
    expect(viewer.get_by_role("button", name="Start research")).to_have_count(0)
    stranger = new_page()
    register(stranger, "Stranger", "admin@stranger.example")
    stranger.goto(address)
    expect(stranger.get_by_role("alert")).to_have_text("Competitor not found.")

    # 5. Removing one also removes its research.
    open_from_menu(admin, "Competitors")
    delta = mine.get_by_role("listitem").filter(has_text="Delta Bread")
    delta.get_by_role("button", name="Remove").click()
    delta.get_by_role("button", name="Yes").click()
    expect(delta).to_have_count(0)


def test_strategy_pages(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Strategy Bakery", "admin@strategy.example")
    invite(admin, viewer, "viewer@strategy.example", "viewer")

    # 1. It needs a complete profile, and then market research.
    open_from_menu(admin, "Strategy")
    start = admin.get_by_role("button", name="Write a strategy")
    expect(admin.get_by_text("A strategy needs a complete")).to_contain_text("Industry")
    expect(start).to_be_disabled()
    fill_in_profile(admin)
    admin.reload()
    expect(admin.get_by_text("No strategy is approved yet.")).to_be_visible()
    start.click()
    expect(admin.get_by_role("alert")).to_contain_text("market research first")
    call(admin, "POST", "/research/market", {"period": "month"})
    work()

    # 2. The page follows the worker by itself.
    admin.get_by_label("Length").select_option("6 months")
    start.click()
    expect(admin.get_by_text("Waiting to start")).to_be_visible()
    work()
    title = admin.get_by_role("heading", level=1)
    expect(title).to_have_text("Sample strategy for 6 months")
    first_page = admin.url
    expect(admin.get_by_text("This is not real advice.")).to_be_visible()
    expect(admin.get_by_text("Research about competitors")).to_be_visible()
    for name in ("Growth opportunities", "Campaign ideas", "Social media strategy"):
        item = admin.get_by_role("region", name=name).get_by_role("listitem")
        expect(item).to_contain_text("Based on: Business profile")

    # 3. A review with a request for changes, which needs a comment.
    status = admin.get_by_role("status")
    admin.get_by_label("Comment").fill("Please look")
    admin.get_by_role("button", name="Send for review").click()
    expect(status).to_contain_text("In review")
    expect(admin.get_by_label("Comment")).to_have_value("")
    admin.get_by_role("button", name="Ask for changes").click()
    expect(admin.get_by_role("alert")).to_contain_text("what should change")
    admin.get_by_label("Comment").fill("Add prices")
    admin.get_by_role("button", name="Ask for changes").click()
    expect(status).to_contain_text("Changes requested")
    history = admin.get_by_role("region", name="History")
    expect(history.get_by_role("listitem")).to_have_count(2)
    expect(history).to_contain_text("Add prices")

    # 4. The AI writes a new version, and the first one is closed.
    admin.get_by_role("button", name="Let the AI write").click()
    expect(admin.get_by_text("Waiting to start")).to_be_visible()
    work()
    expect(status).to_contain_text("Draft")
    expect(admin.get_by_text("follow the changes that you asked for")).to_be_visible()
    second_page = admin.url
    admin.get_by_role("link", name="Made from an earlier strategy").click()
    expect(status).to_contain_text("Replaced")
    assert admin.url == first_page
    expect(admin.get_by_role("button", name="Edit")).to_have_count(0)
    admin.goto(second_page)

    # 5. People change the text, and add and remove items.
    admin.get_by_role("button", name="Edit").click()
    admin.get_by_label("Title", exact=True).fill("Bread for busy parents")
    admin.get_by_role("region", name="Item 2").get_by_role("button").click()
    admin.get_by_role("button", name="Add item").click()
    new = admin.get_by_role("region", name="Item 6")
    new.get_by_label("Part").select_option("Campaign ideas")
    new.get_by_label("Item title").fill("Lunch box week")
    new.get_by_label("Text").fill("Show lunch ideas")
    new.get_by_label("Why").fill("Parents ask for them")
    open_from_menu(admin, "Home")  # the text is not lost by accident
    admin.get_by_role("button", name="Stay on this page").click()
    admin.get_by_role("button", name="Save").click()
    expect(title).to_have_text("Bread for busy parents")
    campaigns = admin.get_by_role("region", name="Campaign ideas")
    expect(campaigns.get_by_role("listitem")).to_have_count(2)
    expect(campaigns).to_contain_text("Added by a person, without evidence")
    expect(admin.get_by_role("region", name="Marketing recommendations")).to_have_count(0)

    # 6. Approved: it is in use, also while a changed copy waits for approval.
    admin.get_by_role("button", name="Send for review").click()
    admin.get_by_role("button", name="Approve").click()
    expect(status).to_contain_text("Approved")
    admin.get_by_role("button", name="Edit").click()
    expect(admin.get_by_text("saved as a new draft")).to_be_visible()
    admin.get_by_label("Title", exact=True).fill("Bread for everyone")
    admin.get_by_role("button", name="Save").click()
    expect(title).to_have_text("Bread for everyone")
    expect(status).to_contain_text("Draft")
    assert admin.url != second_page
    open_from_menu(admin, "Strategy")
    in_use = admin.get_by_role("region", name="In use")
    expect(in_use.get_by_role("link")).to_have_text("Bread for busy parents")
    everything = admin.get_by_role("region", name="All strategies")
    expect(everything.get_by_role("listitem")).to_have_count(3)

    # 7. Rejecting asks once more, and closes it.
    everything.get_by_role("link", name="Bread for everyone").click()
    admin.get_by_role("button", name="Send for review").click()
    admin.get_by_role("button", name="Reject").click()
    admin.get_by_role("button", name="Yes").click()
    expect(status).to_contain_text("Rejected")
    expect(admin.get_by_role("region", name="Next step")).to_have_count(0)

    # 8. A Viewer reads everything and changes nothing.
    open_from_menu(viewer, "Strategy")
    viewer.get_by_role("region", name="In use").get_by_role("link").click()
    expect(viewer.get_by_role("heading", level=1)).to_have_text("Bread for busy parents")
    expect(campaigns_of(viewer)).to_have_count(2)
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    admin.goto("/audit-log")
    row = admin.get_by_role("row", name="Asked for a strategy")
    expect(row).to_contain_text("6 months")


def campaigns_of(page):
    return page.get_by_role("region", name="Campaign ideas").get_by_role("listitem")


def test_stage_4_from_start_to_end(new_page, test_engine, tmp_path, start_worker):
    # 1. Two companies. The first has one person for every role.
    admin, rival, owner = new_page(), new_page(), new_page()
    register(admin, "Theta Bakery", "admin@theta.example")
    register(rival, "Kappa Motors", "admin@kappa.example")
    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@theta.example", role)
    manager = people["marketing_manager"]

    # 2. Nothing starts before the business profile is complete.
    starts = (("/research/market", {"period": "week"}), ("/research/suggestions", None))
    for path, body in starts:
        refused = call(manager, "POST", path, body)
        assert refused["status"] == 409
        assert "Complete the business profile first" in refused["text"]
    fill_in_profile(manager)
    fill_in_profile(rival)
    # A document, so that the research also searches the company's knowledge.
    note = tmp_path / "theta.txt"
    note.write_text("Theta sells sourdough bread to parents in Pune.")
    open_from_menu(manager, "Documents")
    manager.get_by_label("Add documents").set_input_files(note)
    expect(manager.locator("tbody tr")).to_have_count(1)

    # 3. The Marketing Manager asks for everything. Without the worker, it waits.
    open_from_menu(manager, "Competitors")
    mine = manager.get_by_role("region", name="Your competitors")
    mine.get_by_role("button", name="Add competitor").click()
    # An address of this PC, which must not be opened.
    fill_and_save(manager, mine, {"Name": "Iota Bread", "Website": "http://127.0.0.1"})
    ideas = manager.get_by_role("region", name="Suggestions")
    ideas.get_by_role("button", name="Suggest competitors").click()
    expect(ideas.get_by_text("Waiting to start")).to_be_visible()
    mine.get_by_role("link", name="Iota Bread").click()
    competitor_page = manager.url
    manager.get_by_role("button", name="Start research").click()
    expect(manager.get_by_text("Waiting to start")).to_be_visible()
    open_from_menu(manager, "Market research")
    manager.get_by_label("Period").select_option("Weekly")
    manager.get_by_role("button", name="Start research").click()
    expect(manager.get_by_text("Waiting to start")).to_be_visible()
    assert call(rival, "POST", *starts[0])["status"] == 202

    # 4. The real worker does all of it, and the pages follow by themselves.
    start_worker()
    findings = manager.get_by_role("region", name="Findings")
    expect(findings.get_by_role("listitem")).to_have_count(6, timeout=120_000)
    expect(findings.get_by_text("No real source")).to_have_count(6)
    expect(findings).to_contain_text("Theta Bakery")
    manager.goto(competitor_page)
    expect(findings.get_by_role("listitem")).to_have_count(8)
    expect(findings).to_contain_text("not a public website")
    expect(findings).to_contain_text("Text from the competitor's website")
    open_from_menu(manager, "Competitors")
    expect(ideas.get_by_role("listitem")).to_have_count(3)
    open_from_menu(rival, "Market research")
    seen = rival.get_by_role("region", name="Findings")
    expect(seen).to_contain_text("Kappa Motors", timeout=60_000)
    assert "theta" not in rival.locator("body").inner_text().lower()

    # 5. A person decides about suggestions and wrong findings.
    ideas.get_by_role("button", name="Confirm").first.click()
    expect(mine.get_by_role("listitem")).to_have_count(2)
    ideas.get_by_role("button", name="Reject").first.click()
    expect(ideas.get_by_role("listitem")).to_have_count(1)
    open_from_menu(manager, "Market research")
    news = findings.get_by_role("region", name="News")
    news.get_by_role("button", name="Do not use").click()
    expect(news.get_by_text("(not used)")).to_be_visible()

    # 6. Everyone at the company sees that. The server refuses their changes.
    [run] = json.loads(call(admin, "GET", "/research/market")["text"])
    details = json.loads(call(admin, "GET", f"/research/runs/{run['id']}")["text"])
    items = json.loads(call(admin, "GET", "/competitors")["text"])
    iota = next(item for item in items if item["name"] == "Iota Bread")
    idea = next(item for item in items if not item["is_confirmed"])
    changes = [
        ("POST", *starts[0]),
        ("POST", *starts[1]),
        ("POST", f"/research/competitors/{iota['id']}", None),
        ("POST", "/competitors", {"name": "New"}),
        ("PUT", f"/competitors/{iota['id']}", iota | {"name": "Other"}),
        ("POST", f"/competitors/{idea['id']}/confirm", {"version": idea["version"]}),
        ("DELETE", f"/competitors/{iota['id']}?version={iota['version']}", None),
        *(
            ("PATCH", f"/research/findings/{finding['id']}", {"is_used": False})
            for finding in details["findings"]
        ),
    ]
    reads = [
        "/research/market",
        "/research/suggestions",
        f"/research/competitors/{iota['id']}",
        f"/research/runs/{run['id']}",
        "/competitors",
        f"/competitors/{iota['id']}/website",
    ]
    for role in ("social_media_manager", "viewer"):
        page = people[role]
        open_from_menu(page, "Market research")
        shown = page.get_by_role("region", name="Findings")
        expect(shown.get_by_text("(not used)")).to_have_count(1)
        assert [call(page, "GET", path)["status"] for path in reads] == [200] * 6
        for change in changes:
            assert call(page, *change)["status"] == 403, change

    # 7. The rival reaches nothing, even with the right ids.
    for path in reads[2:4] + reads[5:]:
        assert call(rival, "GET", path)["status"] == 404
    for change in changes[2:3] + changes[4:]:
        assert call(rival, *change)["status"] == 404, change
    for path in reads[:2] + reads[4:5]:
        assert "Iota" not in call(rival, "GET", path)["text"]
    after = json.loads(call(admin, "GET", f"/research/runs/{run['id']}")["text"])
    assert after == details
    assert json.loads(call(admin, "GET", "/competitors")["text"]) == items

    # 8. The Super Admin has no access to research at all.
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage4.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage4.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    assert menu(owner) == ["Home", "Companies"]
    for path in reads:
        assert call(owner, "GET", path)["status"] == 403
    for change in changes:
        assert call(owner, *change)["status"] == 403, change

    # 9. The research stays outside of the company's own knowledge.
    found = ask(admin, "sample research about trends")
    expect(found.get_by_text("This is sample text")).to_have_count(0)

    # 10. Removing a competitor removes its research. The rest stays.
    open_from_menu(manager, "Competitors")
    row = mine.get_by_role("listitem").filter(has_text="Iota Bread")
    row.get_by_role("button", name="Remove").click()
    row.get_by_role("button", name="Yes").click()
    expect(row).to_have_count(0)
    assert call(admin, "GET", reads[2])["status"] == 404
    assert call(admin, "GET", reads[3])["status"] == 200

    # 11. The audit log says who did what.
    admin.goto("/audit-log")
    for action, text in (
        ("Asked for market research", "Weekly"),
        ("Asked for competitor suggestions", ""),
        ("Asked for research about a competitor", "Iota Bread"),
        ("Confirmed a suggested competitor", "Sample competitor"),
        ("Switched off a finding", "Sample: news"),
    ):
        row = admin.get_by_role("row", name=action)
        expect(row).to_contain_text("Test Marketing Manager")
        expect(row).to_contain_text(text)
    log = call(rival, "GET", "/audit-log")["text"]
    assert "Iota" not in log


def approve_strategy(page, work):
    """Everything that topics need: research, and an approved strategy."""
    call(page, "POST", "/research/market", {"period": "month"})
    work()
    made = json.loads(call(page, "POST", "/strategies", {"months": 3})["text"])
    work()
    path = f"/strategies/{made['id']}"
    for step, body in (("submit", {}), ("decision", {"action": "approved"})):
        version = json.loads(call(page, "GET", path)["text"])["version"]
        done = call(page, "POST", f"{path}/{step}", body | {"version": version})
        assert done["status"] == 200, done


def next_month_of(page):
    """The month that can always be planned, such as 2027-02-01."""
    return json.loads(call(page, "GET", "/topics/planning")["text"])["months"][-1]


def test_for_whom_why_where_and_how(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Detail Bakery", "admin@detail.example")
    invite(admin, viewer, "viewer@detail.example", "viewer")
    fill_in_profile(admin)

    # 1. Where the company posts, and in which language.
    open_from_menu(admin, "Business profile")
    social = admin.get_by_role("region", name="Social media")
    social.get_by_label("Facebook").check()
    social.get_by_label("Instagram").check()
    social.get_by_label("Language").select_option("Hindi")
    social.get_by_role("button", name="Save").click()
    expect(social.get_by_text("Saved")).to_be_visible()
    social.get_by_label("Facebook").uncheck()
    social.get_by_role("button", name="Save").click()
    expect(social.get_by_text("Saved")).to_be_visible()
    open_from_menu(viewer, "Business profile")
    seen = viewer.get_by_role("region", name="Social media")
    expect(seen).to_contain_text("Instagram")
    expect(seen).to_contain_text("Hindi")
    expect(seen).not_to_contain_text("Facebook")

    # 2. The strategy has its five best opportunities on top.
    call(admin, "POST", "/research/market", {"period": "month"})
    work()
    call(admin, "POST", "/strategies", {"months": 3})
    work()
    open_from_menu(admin, "Strategy")
    admin.get_by_role("link", name="Sample strategy").first.click()
    top = admin.get_by_role("region", name="Top opportunities")
    expect(top.get_by_role("listitem")).to_have_count(5)
    growth = admin.get_by_role("region", name="Growth opportunities")
    expect(growth).to_contain_text("Sample audience")
    admin.get_by_role("button", name="Edit").click()
    first = admin.get_by_role("region", name="Item 1")
    first.get_by_label("Audience").fill("Young parents")
    first.get_by_label("Priority").select_option("High")
    first.get_by_label("When").fill("Weeks 2 to 3")
    first.get_by_label("Top five").select_option("2")
    admin.get_by_role("button", name="Save").click()
    expect(admin.get_by_role("alert")).to_contain_text("same place in the top five")
    first.get_by_label("Top five").select_option("No")
    admin.get_by_role("button", name="Save").click()
    expect(top.get_by_role("listitem")).to_have_count(4)
    for text in ("Young parents", "High", "Weeks 2 to 3"):
        expect(growth).to_contain_text(text)

    # 3. A topic has the same parts, and a time.
    approve_strategy(admin, work)
    month = next_month_of(admin)
    admin.goto(f"/topics?view=month&day={month}")
    admin.get_by_role("button", name="Add topic").click()
    new = admin.get_by_role("region", name="New topic")
    new.get_by_label("Day").fill(f"{month[:8]}15")
    new.get_by_label("Title").fill("How we bake")
    new.get_by_label("Text").fill("Show the oven")
    new.get_by_label("Why").fill("People ask for it")
    new.get_by_label("Time").fill("18:30")
    new.get_by_label("Platform").select_option("Instagram")
    new.get_by_label("Type of post").select_option("Video")
    new.get_by_role("button", name="Save").click()
    admin.get_by_role("list", name="Calendar").get_by_role(
        "link", name="How we bake"
    ).click()
    topic = admin.get_by_role("region", name="Topic")
    for text in ("18:30", "Instagram", "Video"):
        expect(topic).to_contain_text(text)
    expect(topic).not_to_contain_text("Priority")

    # 4. Its platform is ticked already, and a ready post has its time.
    admin.get_by_role("button", name="Approve").click()
    topic_id = admin.url.rsplit("/", 1)[1]
    admin.get_by_role("link", name="Platforms and content").click()
    platforms = admin.get_by_role("region", name="Platforms")
    expect(platforms.get_by_label("Instagram")).to_be_checked()
    expect(platforms.get_by_label("LinkedIn")).not_to_be_checked()
    admin.goto(f"/create?topic={topic_id}&day={month[:8]}20")
    when = admin.get_by_role("textbox", name="Day and time")
    expect(when).to_have_value(f"{month[:8]}20T18:30")


def test_topic_pages(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Topic Bakery", "admin@topic.example")
    invite(admin, viewer, "viewer@topic.example", "viewer")

    # 1. It needs a complete profile and an approved strategy.
    open_from_menu(admin, "Monthly plan")
    plan = admin.get_by_role("button", name="Plan topics")
    expect(admin.get_by_text("Topic planning needs a complete")).to_be_visible()
    expect(admin.get_by_text("Topics need an approved strategy")).to_be_visible()
    expect(plan).to_be_disabled()
    fill_in_profile(admin)
    approve_strategy(admin, work)
    admin.reload()
    month = next_month_of(admin)

    # 2. The calendar opens on the chosen month, and follows the worker by itself.
    admin.get_by_label("Month", exact=True).first.select_option(month)
    admin.get_by_label("Topics", exact=True).select_option("2 a week")
    plan.click()
    expect(admin.get_by_text("Waiting to start")).to_be_visible()
    expect(admin.get_by_text("No topics here yet.")).to_be_visible()
    work()
    calendar = admin.get_by_role("list", name="Calendar")
    links = calendar.get_by_role("link")
    expect(links.first).to_be_visible()
    total = links.count()
    assert total >= 8
    expect(admin.get_by_text("Topics from the AI are not real yet.")).to_be_visible()
    admin.goto(f"/topics?view=month&day={month}")
    expect(links).to_have_count(total)

    # 3. The week is a part of the same plan.
    admin.get_by_role("button", name="Week", exact=True).click()
    expect(calendar.get_by_role("listitem")).to_have_count(7)
    in_week = links.count()
    assert 1 <= in_week < total
    admin.get_by_role("button", name="Next week").click()
    expect(calendar.get_by_role("listitem")).to_have_count(7)
    admin.get_by_role("button", name="Month", exact=True).click()
    expect(links).to_have_count(total)

    # 4. Several topics are approved together.
    review = admin.get_by_role("region", name="To review")
    expect(review.get_by_role("listitem")).to_have_count(total)
    approve = review.get_by_role("button", name="Approve chosen")
    expect(approve).to_be_disabled()
    review.get_by_role("checkbox").nth(0).check()
    review.get_by_role("checkbox").nth(1).check()
    approve.click()
    expect(review.get_by_role("listitem")).to_have_count(total - 2)
    expect(calendar.get_by_role("link", name="Approved")).to_have_count(2)

    # 5. One topic: changes are requested, and the AI writes it again.
    links.nth(2).click()
    status = admin.get_by_role("status")
    title = admin.get_by_role("heading", level=1)
    expect(status).to_contain_text("In review")
    expect(admin.get_by_text("Based on:")).to_be_visible()
    admin.get_by_role("button", name="Ask for changes").click()
    expect(admin.get_by_role("alert")).to_contain_text("what should change")
    admin.get_by_label("Comment").fill("Make it shorter")
    admin.get_by_role("button", name="Ask for changes").click()
    expect(status).to_contain_text("Changes requested")
    admin.get_by_role("button", name="Let the AI write it again").click()
    expect(status).to_contain_text("Waiting")
    work()
    expect(status).to_contain_text("In review")
    expect(title).to_contain_text("written again")
    expect(admin.get_by_role("region", name="History")).to_contain_text(
        "Make it shorter"
    )

    # 6. An approved topic that is changed needs a new review.
    admin.get_by_role("button", name="Approve").click()
    expect(status).to_contain_text("Approved")
    admin.get_by_role("button", name="Edit").click()
    admin.get_by_label("Title").fill("Bread and exams")
    admin.get_by_role("button", name="Save").click()
    expect(title).to_have_text("Bread and exams")
    expect(status).to_contain_text("In review")
    admin.get_by_role("button", name="Reject").click()
    admin.get_by_role("button", name="Yes").click()
    expect(status).to_contain_text("Rejected")
    expect(admin.get_by_role("region", name="Next step")).to_have_count(0)

    # 7. A person adds a topic.
    admin.get_by_role("link", name="Back to the calendar").click()
    expect(links).to_have_count(total)
    admin.get_by_role("button", name="Add topic").click()
    new = admin.get_by_role("region", name="New topic")
    new.get_by_label("Day").fill(f"{month[:8]}15")
    new.get_by_label("Kind").select_option("Educational")
    new.get_by_label("Title").fill("How we bake")
    new.get_by_label("Text").fill("Show the oven")
    new.get_by_label("Why").fill("People ask for it")
    new.get_by_role("button", name="Save").click()
    calendar.get_by_role("link", name="How we bake").click()
    expect(status).to_contain_text("added by Asha Admin")
    expect(admin.get_by_text("Added by a person, without evidence")).to_be_visible()

    # 8. After a newer strategy, the old topics say so.
    approve_strategy(admin, work)
    admin.reload()
    expect(admin.get_by_text("made from an older strategy")).to_be_visible()

    # 9. A Viewer reads everything and changes nothing.
    viewer.goto(f"/topics?view=month&day={month}")
    seen = viewer.get_by_role("list", name="Calendar").get_by_role("link")
    expect(seen).to_have_count(total + 1)
    for name in ("Plan topics", "Add topic", "Approve chosen"):
        expect(viewer.get_by_role("button", name=name)).to_have_count(0)
    seen.first.click()
    expect(viewer.get_by_role("region", name="Topic")).to_be_visible()
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    admin.goto("/audit-log")
    row = admin.get_by_role("row", name="Asked for topics").first
    expect(row).to_contain_text("2 a week")


def test_topic_ideas_and_choosing_for_a_day(new_page, work, monkeypatch):
    texts = {
        "": "Delta | Delta Bakes\nWelcome",
        "blog/diwali": "Diwali gift boxes | Delta Bakes\nSweet boxes for offices",
        "about": "Our story | Delta Bakes\nBaking since 1990",
    }
    pages = [
        {"location": f"https://delta.example/{path}", "text": text}
        for path, text in texts.items()
    ]
    monkeypatch.setattr(worker, "read_website", lambda *_, **__: {"sections": pages})
    admin, viewer = new_page(), new_page()
    register(admin, "Idea Bakery", "admin@idea.example")
    invite(admin, viewer, "viewer@idea.example", "viewer")

    # 1. Without a strategy, ideas can be read but not used for the monthly plan.
    admin.goto(f"/ideas?day={next_month_of(admin)}")
    expect(admin.get_by_text("you need an approved strategy")).to_be_visible()
    expect(admin.get_by_text("No pages yet.")).to_be_visible()
    fill_in_profile(admin)
    added = {"name": "Delta", "website": "delta.example"}
    delta = json.loads(call(admin, "POST", "/competitors", added)["text"])
    call(admin, "POST", f"/research/competitors/{delta['id']}")
    approve_strategy(admin, work)
    month = next_month_of(admin)
    day = f"{month[:8]}15"

    # 2. A day in the calendar leads to ideas for that day.
    admin.goto(f"/topics?view=month&day={month}")
    calendar = admin.get_by_role("list", name="Calendar")
    chosen = admin.get_by_role("region", name="Chosen day")
    calendar.get_by_role("button", name="Open").nth(14).click()
    expect(chosen).to_contain_text("Nothing is planned.")
    chosen.get_by_role("link", name="Find ideas").click()
    expect(admin).to_have_url(re.compile(f"/ideas\\?day={day}"))

    # 3. A competitor's page gives the idea, and a person writes the text.
    ideas = admin.get_by_role("list", name="Pages of competitors")
    expect(ideas.get_by_role("listitem")).to_have_count(2)
    expect(ideas.get_by_role("listitem").first).to_contain_text("Diwali gift boxes")
    ideas.get_by_role("button", name="Use “Diwali gift boxes”").click()
    expect(admin.get_by_label("Day")).to_have_value(day)
    expect(admin.get_by_label("Text")).to_have_value("")
    admin.get_by_label("Title").fill("Our own Diwali boxes")
    admin.get_by_label("Text").fill("Bread and sweets for families")
    admin.get_by_role("button", name="Save").click()
    expect(admin.get_by_role("status")).to_contain_text("Added to")
    expect(ideas.get_by_role("listitem").first).to_contain_text("Already used")

    # 4. Research a subject, and add it without a source.
    admin.get_by_role("searchbox", name="Subject").fill("Diwali gift boxes")
    admin.get_by_role("button", name="Research").click()
    found = admin.get_by_role("list", name="On competitors’ websites")
    expect(found).to_contain_text("Sweet boxes for offices")
    admin.get_by_role("button", name="Add “Diwali gift boxes” as a topic").click()
    admin.get_by_label("Text").fill("A second choice")
    admin.get_by_label("Why").fill("People ask for it")
    admin.get_by_role("button", name="Save").click()

    # 5. Both are choices for the same day: one is approved, one is rejected.
    admin.get_by_role("link", name="Open the calendar").click()
    calendar.get_by_role("button", name="Open").nth(14).click()
    rows = chosen.get_by_role("listitem")
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text("Idea from a competitor")
    expect(rows.nth(1)).to_contain_text("Your own")
    rows.nth(0).get_by_role("button", name="Approve").click()
    expect(rows.nth(0)).to_contain_text("Approved")
    rows.nth(1).get_by_role("button", name="Reject").click()
    rows.nth(1).get_by_role("button", name="Yes").click()
    expect(rows.nth(1)).to_contain_text("Rejected")
    rows.nth(0).get_by_role("link", name="Our own").click()
    expect(admin.get_by_text("Based on: Competitor: Delta")).to_be_visible()
    source = admin.get_by_role("link", name="https://delta.example/blog/diwali")
    expect(source).to_be_visible()

    # 6. A Viewer reads, and changes nothing.
    viewer.goto("/ideas")
    expect(viewer.get_by_text("Our story")).to_be_visible()
    expect(viewer.get_by_role("button", name="Use")).to_have_count(0)
    viewer.goto(f"/topics?view=month&day={month}")
    viewer.get_by_role("button", name="Open").nth(14).click()
    region = viewer.get_by_role("region", name="Chosen day")
    expect(region.get_by_role("listitem")).to_have_count(2)
    expect(region.get_by_role("link", name="Find ideas")).to_have_count(0)


def test_from_a_topic_to_the_results(
    new_page, test_engine, site_storage, monkeypatch
):
    """The short way for beginners: select a topic, write, schedule, and look."""
    monkeypatch.setattr(settings, "storage_dir", site_storage)
    admin, viewer = new_page(), new_page()
    register(admin, "Simple Sweets", "admin@simple.example")
    invite(admin, viewer, "viewer@simple.example", "viewer")

    def publish():
        publisher.publish_due(test_engine, nullcontext(True))

    # 1. Home says what to do first.
    admin.goto("/")
    start = admin.get_by_role("region", name="Getting started")
    expect(start.get_by_role("listitem")).to_have_count(4)
    fill_in_profile(admin)
    admin.reload()
    expect(start.get_by_label("Done")).to_have_count(1)
    start.get_by_role("link", name="Start: Connect").click()
    for name in ("Facebook", "X"):
        row = admin.get_by_role("listitem", name=name, exact=True)
        row.get_by_role("button", name="Connect").click()
        row.get_by_label("Name of the mock account").fill("Simple Page")
        row.get_by_role("button", name="Save").click()
        expect(row.get_by_role("status")).to_contain_text("Mock Connected")

    # 2. Topics from the own knowledge and from a search are collected in one place.
    open_from_menu(admin, "Find topics")
    own = admin.get_by_role("list", name="Topics from your knowledge base")
    own.get_by_role("button", name="for later").first.click()
    expect(own.get_by_text("Saved", exact=True)).to_be_visible()
    admin.get_by_role("searchbox", name="Subject").fill("Diwali offers")
    admin.get_by_role("button", name="Research").click()
    admin.get_by_role("button", name="Save “Diwali offers” for later").click()
    mine = admin.get_by_role("region", name="My topics")
    expect(mine.get_by_role("listitem")).to_have_count(2)

    # 3. One press opens a ready post: title, text, hashtags and the next free day.
    admin.get_by_role("button", name="Create post about “Diwali offers”").click()
    expect(admin).to_have_url(re.compile(r"/create\?idea=\d+"))
    title = admin.get_by_role("textbox", name="Title")
    expect(title).to_have_value("Diwali offers")
    field = admin.get_by_label("Text", exact=True)
    expect(field).not_to_have_value("")
    first = field.input_value()
    expect(admin.get_by_role("textbox", name="Hashtags")).to_have_value(
        re.compile("#Diwali #Offers")
    )
    expect(admin.get_by_role("radio", name="On a day")).to_be_checked()
    expect(admin.get_by_role("textbox", name="Day and time")).to_have_value(
        re.compile("T10:00$")
    )
    admin.get_by_role("button", name="Another version").click()
    expect(field).not_to_have_value(first)
    # All of it can be changed. Here it goes to two platforms, with a picture.
    button = admin.get_by_role("button", name="Schedule")
    expect(button).to_be_disabled()
    text = "Fresh sweets for Diwali. " + "Order early. " * 21
    field.fill(text)
    picture = {"name": "sweets.jpg", "mimeType": "image/jpeg", "buffer": b"\xff\xd8\xff\xe0 picture"}
    admin.get_by_label("Add a picture").set_input_files(picture)
    expect(admin.get_by_role("button", name="Remove sweets.jpg")).to_be_visible()
    admin.get_by_role("checkbox", name="Facebook").check()
    admin.get_by_role("checkbox", name="X").check()
    x = admin.get_by_role("listitem", name="Preview for X")
    expect(x.get_by_text("The text is too long")).to_be_visible()
    expect(button).to_be_disabled()
    x.get_by_role("button", name="Another text").click()
    x.get_by_label("Text for X").fill("Fresh sweets for Diwali")
    expect(button).to_be_enabled()
    month = next_month_of(admin)
    admin.get_by_role("textbox", name="Day and time").fill(f"{month}T18:30")
    admin.get_by_role("button", name="Schedule").click()
    expect(admin.get_by_text("goes out by itself on")).to_be_visible()

    # 4. The calendar shows it, and the day can move or cancel it.
    admin.get_by_role("link", name="Open the calendar").click()
    calendar = admin.get_by_role("list", name="Calendar")
    expect(calendar.get_by_role("link")).to_have_count(2)
    expect(calendar).to_contain_text("18:30, Facebook, Scheduled (mock)")
    calendar.get_by_role("button", name="Open").first.click()
    chosen = admin.get_by_role("region", name="Chosen day")
    facebook = chosen.get_by_role("listitem", name="Diwali offers, Facebook")
    facebook.get_by_role("button", name="Publish now").click()
    facebook.get_by_role("button", name="Yes").click()
    expect(facebook).to_have_count(0)  # it is on today now
    second = chosen.get_by_role("listitem", name="Diwali offers, X")
    second.get_by_role("button", name="Another time").click()
    second.get_by_label("Day and time").fill(f"{month}T09:00")
    second.get_by_role("button", name="Schedule").click()
    expect(calendar).to_contain_text("09:00, X")
    publish()

    # 5. The topic is used up. Another post goes out at once, without a topic.
    chosen.get_by_role("link", name="Create post for this day").click()
    at = admin.get_by_role("textbox", name="Day and time")
    expect(at).to_have_value(f"{month}T10:00")
    admin.get_by_role("button", name="Choose one of my topics").click()
    expect(
        admin.get_by_role("list", name="My topics").get_by_role("listitem")
    ).to_have_count(1)
    admin.get_by_role("textbox", name="Title").fill("Open today")
    admin.get_by_role("button", name="Write the post for me").click()
    expect(admin.get_by_label("Text", exact=True)).not_to_have_value("")
    admin.get_by_label("Text", exact=True).fill("We are open today")
    admin.get_by_role("checkbox", name="Facebook").check()
    admin.get_by_role("radio", name="Now").check()
    admin.get_by_role("button", name="Post now").click()
    expect(admin.get_by_text("within a few seconds")).to_be_visible()
    publish()

    # 6. The status chart counts them, and says that they were mocks.
    open_from_menu(admin, "Analytics")
    status = admin.get_by_role("region", name="Status of your posts")
    expect(status.get_by_role("listitem").nth(0)).to_contain_text("Scheduled1 mock")
    expect(status.get_by_role("listitem").nth(1)).to_contain_text("Published2 mock")
    open_from_menu(admin, "Home")
    expect(start).to_have_count(0)

    # 7. A Viewer looks, and cannot post.
    viewer.goto("/create")
    expect(viewer.get_by_role("heading", name="Welcome")).to_be_visible()
    expect(viewer.get_by_role("link", name="Create post")).to_have_count(0)
    viewer.goto("/ideas")
    region = viewer.get_by_role("region", name="My topics")
    expect(region.get_by_role("listitem")).to_have_count(1)
    expect(viewer.get_by_role("button", name="Create post")).to_have_count(0)


def approve_topic(page, **values):
    """Adds a topic for the first day that can be planned, and approves it."""
    body = {"planned_on": next_month_of(page), "kind": "event", "title": "Diwali"}
    body |= {"text": "T", "reasoning": "R"} | values
    topic = json.loads(call(page, "POST", "/topics", body)["text"])
    chosen = [{"id": topic["id"], "version": topic["version"]}]
    decision = {"topics": chosen, "action": "approved"}
    assert call(page, "POST", "/topics/decision", decision)["status"] == 200
    return topic


def test_content_pages(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Content Bakery", "admin@content.example")
    invite(admin, viewer, "viewer@content.example", "viewer")
    fill_in_profile(admin)
    approve_strategy(admin, work)
    brand = {"version": 0, "banned_words": ["cheap"]}
    assert call(admin, "PUT", "/brand", brand)["status"] == 200

    # 1. The overview shows approved topics, also those without content.
    open_from_menu(admin, "Content")
    expect(admin.get_by_text("No approved topics in this month")).to_be_visible()
    topic = approve_topic(admin)
    admin.goto(f"/content?day={topic['planned_on']}")
    row = admin.get_by_role("list", name="Topics").get_by_role("listitem")
    expect(row).to_contain_text("No platforms yet")
    admin.goto(f"/topics/{topic['id']}")
    admin.get_by_role("link", name="Platforms and content").click()

    # 2. Platforms are chosen, and the page follows the worker by itself.
    menu = admin.get_by_role("navigation").get_by_role("link", name="Content")
    expect(menu).to_have_attribute("aria-current", "page")
    platforms = admin.get_by_role("region", name="Platforms")
    write = platforms.get_by_role("button", name="Write content")
    expect(write).to_be_disabled()
    for name in ("Instagram", "X", "YouTube"):
        platforms.get_by_label(name, exact=True).check()
    write.click()
    x = admin.get_by_role("region", name="X", exact=True)
    instagram = admin.get_by_role("region", name="Instagram", exact=True)
    youtube = admin.get_by_role("region", name="YouTube", exact=True)
    expect(x.get_by_role("status")).to_contain_text("Waiting")
    expect(x.get_by_role("button")).to_have_count(0)
    expect(platforms.get_by_role("checkbox")).to_have_count(3)
    work()
    expect(x.get_by_role("status")).to_contain_text("Draft")
    expect(x.get_by_role("status")).to_contain_text("Sample")
    expect(x).to_contain_text("This is sample text for X")
    expect(youtube).to_contain_text("Description")
    expect(youtube).not_to_contain_text("Caption")
    expect(youtube).to_contain_text("A video is missing.")

    # 3. Too long text is saved, with a clear warning. So are banned words.
    x.get_by_role("button", name="Edit").click()
    expect(x.get_by_text("At most 280 characters")).to_be_visible()
    x.get_by_label("Caption").fill("Cheap " + "a" * 280)
    x.get_by_label("Hashtags").fill("#Bread, fresh")
    x.get_by_role("button", name="Save").click()
    expect(x).to_contain_text("Cannot be posted like this")
    expect(x).to_contain_text("The text is too long")
    expect(x).to_contain_text("“cheap” is a banned word")
    expect(x).to_contain_text("#Bread #fresh")
    admin.reload()
    x.get_by_role("button", name="Edit").click()
    x.get_by_label("Caption").fill("Fresh bread")
    x.get_by_role("button", name="Save").click()
    expect(x).to_contain_text("Fresh bread")
    expect(x).not_to_contain_text("Cannot be posted")

    # 4. The AI writes one platform again. The old text stays readable.
    again = x.get_by_role("button", name="Let the AI write it again")
    again.click()
    expect(x.get_by_role("alert")).to_contain_text("what should change")
    x.get_by_label("What should change?").fill("Say more about Diwali")
    again.click()
    expect(x.get_by_role("status")).to_contain_text("Waiting")
    work()
    expect(x).to_contain_text("written again")
    x.get_by_text("Older texts").click()
    expect(x).to_contain_text("Say more about Diwali")
    expect(x).to_contain_text("Fresh bread")

    # 5. Pictures belong to the topic, and are chosen for each platform.
    files = admin.get_by_role("region", name="Files")
    picture = admin.screenshot(type="jpeg")
    add = files.get_by_label("Add pictures and videos")
    add.set_input_files(
        [
            {"name": "oven.jpg", "mimeType": "", "buffer": picture},
            {"name": "notes.txt", "mimeType": "", "buffer": b"Text"},
            {"name": "fake.png", "mimeType": "", "buffer": picture},
        ]
    )
    expect(files.get_by_role("alert").nth(0)).to_contain_text("notes.txt: This type")
    expect(files.get_by_role("alert").nth(1)).to_contain_text("fake.png: This is not")
    expect(files.get_by_role("listitem")).to_have_count(1)
    shown = "image => image.decode().then(() => image.naturalWidth)"
    assert files.locator("img").evaluate(shown) > 0  # it really is shown
    expect(instagram).to_contain_text("A picture or video is missing.")
    instagram.get_by_label("oven.jpg").check()
    expect(instagram).not_to_contain_text("Cannot be posted")
    expect(youtube.get_by_label("oven.jpg")).not_to_be_checked()
    files.get_by_role("button", name="Remove oven.jpg").click()
    files.get_by_role("button", name="Yes").click()
    expect(files.get_by_role("alert").last).to_contain_text("used by the content")

    # 6. Somebody else changed the text while it was being edited.
    x.get_by_role("button", name="Edit").click()
    x.get_by_label("Caption").fill("My version")
    contents = json.loads(
        call(admin, "GET", f"/topics/{topic['id']}/contents")["text"]
    )
    theirs = next(c for c in contents if c["platform"] == "x")
    body = {"version": theirs["version"], "caption": "Their version"}
    assert call(admin, "PUT", f"/contents/{theirs['id']}", body)["status"] == 200
    instagram.get_by_label("oven.jpg").uncheck()  # loads everything again
    expect(instagram).to_contain_text("Cannot be posted")
    x.get_by_role("button", name="Save").click()
    expect(x.get_by_role("alert")).to_contain_text("Someone else changed this")
    expect(x.get_by_label("Caption")).to_have_value("My version")  # nothing is lost
    x.get_by_role("button", name="Cancel").click()
    expect(x).to_contain_text("Their version")

    # 7. A platform is taken away after a confirmation, and can come back.
    youtube.get_by_role("button", name="Take away").click()
    youtube.get_by_role("button", name="Yes").click()
    expect(youtube).to_have_count(0)
    expect(platforms.get_by_label("YouTube")).to_be_visible()

    # 8. When the topic changes, the content stays and says so.
    path = f"/topics/{topic['id']}"
    now = json.loads(call(admin, "GET", path)["text"])
    names = ("version", "planned_on", "kind", "title", "text", "reasoning")
    changed = {name: now[name] for name in names} | {"title": "Holi"}
    assert call(admin, "PUT", path, changed)["status"] == 200
    admin.reload()
    expect(x).to_contain_text("The topic was changed after this was written.")
    expect(admin.get_by_text("Approve this topic first.")).to_be_visible()
    expect(platforms).to_have_count(0)
    admin.get_by_role("link", name="Back to all content").click()
    expect(row).to_contain_text("Holi")
    expect(row).to_contain_text("Instagram: Has problems")
    expect(row).to_contain_text("X: Draft")

    # 9. A Viewer reads everything and changes nothing.
    viewer.goto(f"/content/{topic['id']}")
    expect(viewer.get_by_role("region", name="X", exact=True)).to_contain_text("Their")
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    expect(viewer.get_by_role("main").get_by_role("checkbox")).to_have_count(0)
    expect(viewer.locator("input[type=file]")).to_have_count(0)
    admin.goto("/audit-log")
    log = admin.get_by_role("row", name="Took away a platform")
    expect(log).to_contain_text("Diwali, YouTube")


def test_content_approval_pages(new_page, work):
    admin, viewer = new_page(), new_page()
    register(admin, "Review Bakery", "admin@review.example")
    invite(admin, viewer, "viewer@review.example", "viewer")
    fill_in_profile(admin)
    approve_strategy(admin, work)
    topic = approve_topic(admin)
    body = {"version": topic["version"] + 1, "platforms": ["linkedin", "x", "youtube"]}
    contents_url = f"/topics/{topic['id']}/contents"
    assert call(admin, "POST", contents_url, body)["status"] == 202
    work()
    url = f"/content/{topic['id']}"

    def box(page, name):
        return page.get_by_role("region", name=name, exact=True)

    # 1. A draft with problems cannot be sent. One without problems can.
    admin.goto(url)
    x, linkedin, youtube = (box(admin, n) for n in ("X", "LinkedIn", "YouTube"))
    status = x.get_by_role("status")
    send = x.get_by_role("button", name="Send to review")
    expect(youtube.get_by_role("button", name="Send to review")).to_be_disabled()
    send.click()
    expect(status).to_contain_text("In review")
    expect(send).to_have_count(0)

    # 2. A request for changes needs a comment, and everybody can read it.
    ask = x.get_by_role("button", name="Ask for changes")
    ask.click()
    expect(x.get_by_role("alert")).to_contain_text("what should change")
    x.get_by_label("Comment").fill("Say more about Diwali")
    ask.click()
    expect(status).to_contain_text("Changes requested")
    expect(x).to_contain_text("Asked to change: Say more about Diwali")
    expect(x.get_by_role("button", name="Take away")).to_have_count(0)
    viewer.goto(url)
    expect(box(viewer, "X")).to_contain_text("Say more about Diwali")
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)

    # 3. The AI follows it without another comment.
    x.get_by_role("button", name="Let the AI write it again").click()
    expect(status).to_contain_text("Waiting")
    work()
    expect(x).to_contain_text("written again")
    expect(status).to_contain_text("Draft")
    send.click()
    expect(status).to_contain_text("In review")

    # 4. Editing during the review makes it a draft again.
    x.get_by_role("button", name="Edit").click()
    x.get_by_label("Caption").fill("Sweets for Diwali")
    x.get_by_role("button", name="Save").click()
    expect(status).to_contain_text("Draft")
    send.click()
    expect(status).to_contain_text("In review")
    linkedin.get_by_role("button", name="Send to review").click()
    expect(linkedin.get_by_role("status")).to_contain_text("In review")

    # 5. Several are approved together in the overview.
    month = f"/content?day={topic['planned_on']}"
    viewer.goto(month)
    expect(viewer.get_by_text("X: In review")).to_be_visible()
    expect(viewer.get_by_role("region", name="To review")).to_have_count(0)
    admin.goto(month)
    review = admin.get_by_role("region", name="To review")
    expect(review.get_by_role("listitem")).to_have_count(2)
    expect(review).to_contain_text("Sweets for Diwali")
    approve = review.get_by_role("button", name="Approve chosen")
    expect(approve).to_be_disabled()
    review.get_by_label("Choose Diwali, X").check()
    review.get_by_label("Choose Diwali, LinkedIn").check()
    approve.click()
    expect(review).to_have_count(0)
    expect(admin.get_by_text("X: Approved")).to_be_visible()
    expect(admin.get_by_text("LinkedIn: Approved")).to_be_visible()

    # 6. The history says who did what.
    admin.goto(url)
    x.get_by_text("Older texts and history").click()
    history = x.get_by_role("region", name="History").get_by_role("listitem")
    expect(history).to_have_count(5)
    expect(history.last).to_contain_text("Approved")
    expect(history.last).to_contain_text("Asha Admin")

    # 7. When the topic changes, the approval does not count any more.
    path = f"/topics/{topic['id']}"
    now = json.loads(call(admin, "GET", path)["text"])
    names = ("version", "planned_on", "kind", "title", "text", "reasoning")
    changed = {name: now[name] for name in names} | {"text": "Other"}
    assert call(admin, "PUT", path, changed)["status"] == 200
    chosen = [{"id": topic["id"], "version": now["version"] + 1}]
    decision = {"topics": chosen, "action": "approved"}
    assert call(admin, "POST", "/topics/decision", decision)["status"] == 200
    admin.reload()
    expect(x).to_contain_text("The approval does not count any more.")
    admin.goto(month)
    expect(admin.get_by_text("X: Needs a new approval")).to_be_visible()
    admin.goto(url)
    send.click()
    x.get_by_role("button", name="Approve").click()
    expect(status).to_contain_text("Approved")
    expect(x).not_to_contain_text("The topic was changed")

    # 8. Rejected content is closed.
    linkedin.get_by_role("button", name="Send to review").click()
    linkedin.get_by_role("button", name="Reject").click()
    linkedin.get_by_role("button", name="Yes").click()
    expect(linkedin.get_by_role("status")).to_contain_text("Rejected")
    expect(linkedin.get_by_role("button")).to_have_count(0)


def approve_content(page, work, topic, platforms):
    """Lets the AI write content for a topic, and approves all of it."""
    url = f"/topics/{topic['id']}/contents"
    body = {"version": topic["version"] + 1, "platforms": platforms}
    assert call(page, "POST", url, body)["status"] == 202
    work()
    for content in json.loads(call(page, "GET", url)["text"]):
        body = {"version": content["version"]}
        sent = call(page, "POST", f"/contents/{content['id']}/submit", body)
        assert sent["status"] == 200, sent
    written = json.loads(call(page, "GET", url)["text"])
    keys = ("id", "version", "topic_version")
    chosen = [{key: content[key] for key in keys} for content in written]
    body = {"contents": chosen, "action": "approved"}
    done = call(page, "POST", "/contents/decision", body)
    assert done["status"] == 200, done
    now = json.loads(call(page, "GET", url)["text"])
    return {content["platform"]: content for content in now}


def make_late(test_engine, content_id):
    """As if the worker had not been running for the last 20 minutes."""
    time_before = utc_now() - timedelta(minutes=20)
    with test_engine.begin() as connection:
        late = update(Post).where(Post.content_id == content_id, Post.is_active)
        assert connection.execute(late.values(scheduled_at=time_before)).rowcount == 1


def test_publishing_pages(new_page, work, test_engine):
    admin, manager, viewer = new_page(), new_page(), new_page()
    register(admin, "Posting Bakery", "admin@posting.example")
    invite(admin, manager, "manager@posting.example", "marketing_manager")
    invite(admin, viewer, "viewer@posting.example", "viewer")
    fill_in_profile(admin)
    approve_strategy(admin, work)
    topic = approve_topic(admin)
    made = approve_content(admin, work, topic, ["linkedin", "facebook", "x"])

    def publish():
        publisher.publish_due(test_engine, nullcontext(True))

    # 1. Accounts. The Marketing Manager sees them, but cannot connect one.
    open_from_menu(admin, "Accounts")
    platforms = admin.get_by_role("list", name="Platforms").get_by_role("listitem")
    expect(platforms).to_have_count(6)
    for name in ("LinkedIn", "Facebook"):
        row = platforms.filter(has_text=name)
        expect(row.get_by_role("status")).to_contain_text("Not connected")
        row.get_by_role("button", name="Connect").click()
        row.get_by_label("Name of the mock account").fill("Bakery Page")
        row.get_by_role("button", name="Save").click()
        expect(row.get_by_role("status")).to_contain_text("Mock Connected")
    manager.goto("/accounts")
    expect(manager.get_by_text("Bakery Page")).to_have_count(2)
    expect(manager.get_by_role("main").get_by_role("button")).to_have_count(0)

    # 2. Without an account nothing can be planned.
    page_url = f"/content/{topic['id']}"
    manager.goto(page_url)
    linkedin, facebook, x = (
        manager.get_by_role("region", name=name, exact=True)
        for name in ("LinkedIn", "Facebook", "X")
    )
    x.get_by_role("button", name="Publish now").click()
    x.get_by_role("button", name="Yes").click()
    expect(x.get_by_role("alert")).to_contain_text("Connect an account for X")

    # 3. Planned content is closed for editing, until the post is cancelled.
    linkedin.get_by_role("button", name="Schedule").click()
    at = linkedin.get_by_label("Day and time")
    expect(at).to_have_value(f"{topic['planned_on']}T10:00")
    at.fill(f"{topic['planned_on']}T18:30")
    linkedin.get_by_role("button", name="Schedule").click()
    post = linkedin.get_by_role("region", name="Publishing")
    expect(post.get_by_role("status")).to_contain_text("Scheduled")
    expect(linkedin.get_by_role("button", name="Edit")).to_have_count(0)

    # 4. The list of posts: another time, and cancel.
    open_from_menu(manager, "Publishing")
    planned = manager.get_by_role("region", name="Planned")
    expect(planned.get_by_role("listitem")).to_have_count(1)
    planned.get_by_role("button", name="Another time").click()
    planned.get_by_label("Day and time").fill(f"{topic['planned_on']}T09:15")
    planned.get_by_role("button", name="Schedule").click()
    expect(planned.get_by_role("button", name="Another time")).to_be_visible()
    calendar = manager.get_by_role("list", name="Calendar")
    manager.goto(f"/calendar?day={topic['planned_on']}")
    expect(calendar.get_by_role("link")).to_have_count(3)
    expect(calendar).to_contain_text("09:15, LinkedIn, Scheduled (mock)")
    manager.get_by_label("Status").select_option("approved")
    expect(calendar.get_by_role("link")).to_have_count(2)
    manager.get_by_label("Platform").select_option("linkedin")
    expect(calendar.get_by_role("link")).to_have_count(0)
    expect(manager.get_by_text("Nothing with this filter.")).to_be_visible()
    manager.get_by_label("Status").select_option("")
    manager.get_by_role("button", name="Week").click()
    expect(calendar.get_by_role("link")).to_have_count(1)
    manager.goto("/publishing")
    planned.get_by_role("button", name="Cancel post").click()
    planned.get_by_role("button", name="Yes").click()
    history = manager.get_by_role("region", name="History")
    expect(history.get_by_role("listitem")).to_contain_text("Cancelled")
    expect(planned.get_by_role("listitem")).to_have_count(0)

    # 5. Publish now. The page says clearly that it was only a mock.
    manager.goto(page_url)
    expect(linkedin.get_by_role("button", name="Edit")).to_be_visible()
    linkedin.get_by_role("button", name="Publish now").click()
    linkedin.get_by_role("button", name="Yes").click()
    expect(post.get_by_role("status")).to_contain_text("Scheduled")
    publish()
    expect(post.get_by_role("status")).to_contain_text("Mock Published")
    expect(post).to_contain_text("nothing was really posted")
    expect(linkedin.get_by_role("button")).to_have_count(0)

    # 6. A post that is too late is not sent. A person decides about it.
    content = made["facebook"]
    body = {"version": content["version"], "at": f"{topic['planned_on']}T10:00"}
    sent = call(manager, "POST", f"/contents/{content['id']}/post", body)
    assert sent["status"] == 201, sent
    make_late(test_engine, content["id"])
    publish()
    manager.goto("/publishing")
    attention = manager.get_by_role("region", name="Needs your decision")
    expect(attention.get_by_role("status")).to_contain_text("Missed")
    expect(attention).to_contain_text("The worker was not running")
    viewer.goto("/publishing")
    expect(viewer.get_by_text("The worker was not running")).to_be_visible()
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    attention.get_by_role("button", name="Try again now").click()
    attention.get_by_role("button", name="Yes").click()
    expect(attention).to_have_count(0)
    publish()
    expect(history.get_by_role("listitem")).to_have_count(3)
    expect(facebook).to_have_count(0)
    manager.goto(f"/content?day={topic['planned_on']}")
    expect(manager.get_by_text("Facebook: Published")).to_be_visible()

    # 7. Disconnecting asks first.
    admin.reload()
    row = platforms.filter(has_text="LinkedIn")
    row.get_by_role("button", name="Disconnect").click()
    row.get_by_role("button", name="Yes").click()
    expect(row.get_by_role("status")).to_contain_text("Not connected")
    expect(row.get_by_role("button", name="Connect again")).to_be_visible()


def test_stage_5_from_start_to_end(new_page, test_engine, start_worker):
    # 1. Two companies. The first has one person for every role.
    admin, rival, owner = new_page(), new_page(), new_page()
    register(admin, "Sigma Bakery", "admin@sigma.example")
    register(rival, "Omega Motors", "admin@omega.example")
    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@sigma.example", role)
    manager = people["marketing_manager"]

    # 2. Nothing starts without a profile and market research.
    start = ("POST", "/strategies", {"months": 3})
    assert "Complete the business profile" in call(manager, *start)["text"]
    for page in (manager, rival):
        fill_in_profile(page)
        refused = call(page, *start)
        assert refused["status"] == 409
        assert "market research first" in refused["text"]
        research = call(page, "POST", "/research/market", {"period": "month"})
        assert research["status"] == 202
    # Research that is only waiting is not enough either.
    assert call(manager, *start)["status"] == 409

    # 3. The real worker does the research, and then writes the strategies.
    start_worker()
    open_from_menu(manager, "Market research")
    findings = manager.get_by_role("region", name="Findings")
    expect(findings.get_by_role("listitem")).to_have_count(6, timeout=120_000)
    open_from_menu(rival, "Market research")
    seen = rival.get_by_role("region", name="Findings")
    expect(seen.get_by_role("listitem")).to_have_count(6, timeout=60_000)
    assert call(rival, *start)["status"] == 202
    open_from_menu(manager, "Strategy")
    manager.get_by_role("button", name="Write a strategy").click()
    title = manager.get_by_role("heading", level=1)
    expect(title).to_have_text("Sample strategy for 3 months", timeout=120_000)
    status = manager.get_by_role("status")
    expect(status).to_contain_text("Draft")  # the AI decides nothing
    first_url = manager.url
    path = f"/strategies/{first_url.rsplit('/', 1)[1]}"

    def read(page, where=path):
        return json.loads(call(page, "GET", where)["text"])

    # 4. The manager sends it, the admin asks for changes, the real AI program
    #    writes a new version, and the manager improves it.
    manager.get_by_role("button", name="Send for review").click()
    expect(status).to_contain_text("In review")
    admin.goto(first_url)
    admin.get_by_label("Comment").fill("More about sourdough")
    admin.get_by_role("button", name="Ask for changes").click()
    expect(admin.get_by_role("status")).to_contain_text("Changes requested")
    manager.reload()
    expect(manager.get_by_text("More about sourdough")).to_be_visible()
    manager.get_by_role("button", name="Let the AI write").click()
    expect(status).to_contain_text("Draft", timeout=120_000)
    assert manager.url != first_url
    assert read(admin)["status"] == "replaced"
    manager.get_by_role("button", name="Edit").click()
    manager.get_by_label("Title", exact=True).fill("Sourdough for Pune")
    manager.get_by_role("button", name="Save").click()
    expect(title).to_have_text("Sourdough for Pune")

    # 5. Somebody who still has the old text on the screen cannot approve it.
    manager.get_by_role("button", name="Send for review").click()
    expect(status).to_contain_text("In review")
    admin.goto(manager.url)
    approve = admin.get_by_role("button", name="Approve")
    expect(approve).to_be_visible()
    manager.get_by_role("button", name="Edit").click()
    manager.get_by_label("Summary").fill("Bread that families trust")
    manager.get_by_role("button", name="Save").click()
    expect(status).to_contain_text("Draft")
    approve.click()
    expect(admin.get_by_role("alert")).to_contain_text("Someone else changed this")
    manager.get_by_role("button", name="Send for review").click()
    expect(status).to_contain_text("In review")
    admin.reload()
    expect(admin.get_by_text("Bread that families trust")).to_be_visible()
    approve.click()
    expect(admin.get_by_role("status")).to_contain_text("Approved")
    approved = f"/strategies/{admin.url.rsplit('/', 1)[1]}"

    # 6. Another strategy is approved by its own author, and takes over.
    open_from_menu(manager, "Strategy")
    manager.get_by_label("Length").select_option("1 month")
    manager.get_by_role("button", name="Write a strategy").click()
    expect(title).to_have_text("Sample strategy for 1 month", timeout=120_000)
    expect(status).to_contain_text("Draft", timeout=120_000)
    assert read(admin, approved)["status"] == "approved"  # still in use
    manager.get_by_role("button", name="Send for review").click()
    manager.get_by_role("button", name="Approve").click()
    expect(status).to_contain_text("Approved")
    last = f"/strategies/{manager.url.rsplit('/', 1)[1]}"
    assert read(admin, approved)["status"] == "replaced"
    rows = read(admin, "/strategies")
    assert [row["status"] for row in rows] == ["approved", "replaced", "replaced"]
    assert all(row["is_sample"] for row in rows)

    # 7. The others only read. The server refuses their changes, and the rival's.
    strategy = read(admin, last)
    version = {"version": strategy["version"]}
    text = {name: strategy[name] for name in ("title", "summary", "items")}
    changes = [
        ("PUT", last, version | text | {"title": "Stolen"}),
        ("POST", f"{last}/submit", version),
        ("POST", f"{last}/decision", version | {"action": "rejected"}),
        ("POST", f"{last}/new-version", version),
    ]
    for role in ("social_media_manager", "viewer"):
        page = people[role]
        open_from_menu(page, "Strategy")
        page.get_by_role("region", name="In use").get_by_role("link").click()
        expect(page.get_by_text("This is not real advice.")).to_be_visible()
        expect(page.get_by_role("main").get_by_role("button")).to_have_count(0)
        for change in (start, *changes):
            assert call(page, *change)["status"] == 403, change
    for change in (("GET", last), ("GET", approved), *changes):
        assert call(rival, *change)["status"] == 404, change
    rival.goto(manager.url)
    expect(rival.get_by_role("alert")).to_contain_text("Strategy not found")
    assert len(read(rival, "/strategies")) == 1
    assert "Sourdough" not in call(rival, "GET", "/strategies")["text"]
    assert read(admin, last) == strategy

    # 8. The Super Admin has no access to strategies at all.
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage5.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage5.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    reads = [("GET", "/strategies"), ("GET", last)]
    for change in (*reads, start, *changes):
        assert call(owner, *change)["status"] == 403, change

    # 9. The history and the audit log say who did what.
    reviews = read(admin, approved)["reviews"]
    assert [(r["user_name"], r["action"]) for r in reviews] == [
        ("Test Marketing Manager", "submitted"),
        ("Test Marketing Manager", "submitted"),
        ("Asha Admin", "approved"),
    ]
    admin.goto("/audit-log")
    for action, person, details in (
        ("Asked for a strategy", "Test Marketing Manager", "3 months"),
        ("Asked for changes to a strategy", "Asha Admin", "Sample strategy"),
        ("Asked the AI for a new version", "Test Marketing Manager", "Sample strategy"),
        ("Changed a strategy", "Test Marketing Manager", "Sourdough for Pune"),
        ("Approved a strategy", "Asha Admin", "Sourdough for Pune"),
    ):
        row = admin.get_by_role("row", name=action).filter(has_text=details)
        expect(row.first).to_contain_text(person)
    assert "More about sourdough" not in call(admin, "GET", "/audit-log")["text"]
    assert "Sourdough" not in call(rival, "GET", "/audit-log")["text"]


def test_stage_6_from_start_to_end(new_page, test_engine, start_worker):
    # 1. Two companies. The first has one person for every role.
    admin, rival, owner = new_page(), new_page(), new_page()
    register(admin, "Lambda Bakery", "admin@stage6-bakery.example")
    register(rival, "Kappa Motors", "admin@stage6-motors.example")
    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@stage6-bakery.example", role)
    manager, social = people["marketing_manager"], people["social_media_manager"]

    def read(page, path):
        answer = call(page, "GET", path)
        assert answer["status"] == 200, answer
        return json.loads(answer["text"])

    def work():
        """Waits until the real worker has nothing left to do."""
        for _ in range(180):
            rows = [
                row
                for page in (manager, rival)
                for path in ("/research/market", "/strategies", "/topics/plans")
                for row in read(page, path)
            ]
            assert "failed" not in [row["status"] for row in rows], rows
            if not {"waiting", "running", "writing"} & {row["status"] for row in rows}:
                return
            time.sleep(1)
        raise AssertionError("The worker did not finish.")

    # 2. No topics without an approved strategy. The real worker writes it first.
    month = next_month_of(manager)
    start = ("POST", "/topics/plans", {"month": month, "per_week": 3})
    fill_in_profile(manager)
    fill_in_profile(rival)
    refused = call(manager, *start)
    assert refused["status"] == 409
    assert "Approve a strategy first" in refused["text"]
    start_worker()
    approve_strategy(manager, work)

    # 3. The Social Media Manager asks for a month, and the worker writes it.
    open_from_menu(social, "Monthly plan")
    social.get_by_label("Month", exact=True).first.select_option(month)
    social.get_by_label("Topics", exact=True).select_option("3 a week")
    social.get_by_role("button", name="Plan topics").click()
    calendar = social.get_by_role("list", name="Calendar")
    links = calendar.get_by_role("link")
    expect(links.first).to_be_visible(timeout=120_000)
    work()
    calendar_url = f"/topics?view=month&day={month}"
    end = date.fromisoformat(month) + timedelta(days=30)
    in_month = f"/topics?start={month}&end={end}"
    topics = read(social, in_month)
    assert len(topics) >= 12
    assert all(t["is_sample"] and t["evidence"] for t in topics)
    assert {t["status"] for t in topics} == {"in_review"}  # the AI decides nothing
    # The month is full, so asking again does not double it.
    again = call(social, *start)
    assert again["status"] == 409
    assert "already has enough topics" in again["text"]

    # 4. The week shows a part of the same topics.
    social.get_by_role("button", name="Week", exact=True).click()
    expect(calendar.get_by_role("listitem")).to_have_count(7)
    expect(links.first).to_be_visible()
    assert links.count() <= 3

    # 5. The admin asks for changes to one topic, and the AI writes only that one.
    first, second, third, *_ = topics
    url = f"/topics/{first['id']}"
    status = admin.get_by_role("status")
    admin.goto(url)
    admin.get_by_label("Comment").fill("Say more about sourdough")
    admin.get_by_role("button", name="Ask for changes").click()
    expect(status).to_contain_text("Changes requested")
    social.goto(url)
    expect(social.get_by_text("Say more about sourdough")).to_be_visible()
    social.get_by_role("button", name="Let the AI write it again").click()
    title = social.get_by_role("heading", level=1)
    expect(title).to_contain_text("written again", timeout=120_000)
    now = {t["id"]: t for t in read(social, in_month)}
    assert now[first["id"]]["planned_on"] == first["planned_on"]
    assert [now[t["id"]] for t in topics[1:]] == topics[1:]

    # 6. Somebody who still has the old text on the screen cannot approve it.
    approve = admin.get_by_role("button", name="Approve")
    admin.reload()
    expect(approve).to_be_visible()
    social.get_by_role("button", name="Edit").click()
    social.get_by_label("Title").fill("Sourdough on Sundays")
    social.get_by_role("button", name="Save").click()
    expect(title).to_have_text("Sourdough on Sundays")
    approve.click()
    expect(admin.get_by_role("alert")).to_contain_text("Someone else changed this")
    admin.reload()
    expect(admin.get_by_text("Sourdough on Sundays").first).to_be_visible()
    approve.click()
    expect(status).to_contain_text("Approved")

    # 7. Several together: all or none, and only what was on the screen.
    chosen = [{"id": t["id"], "version": t["version"]} for t in (second, third)]
    stale = [chosen[0], chosen[1] | {"version": chosen[1]["version"] + 1}]
    body = {"topics": stale, "action": "approved"}
    assert call(manager, "POST", "/topics/decision", body)["status"] == 409
    assert read(manager, f"/topics/{second['id']}")["status"] == "in_review"
    manager.goto(calendar_url)
    review = manager.get_by_role("region", name="To review")
    review.get_by_role("checkbox").nth(0).check()
    review.get_by_role("checkbox").nth(1).check()
    review.get_by_role("button", name="Approve chosen").click()
    shown = manager.get_by_role("list", name="Calendar")
    expect(shown.get_by_role("link", name="Approved")).to_have_count(3)

    # 8. An approved topic that is changed needs a new approval.
    social.goto(url)
    expect(social.get_by_role("status")).to_contain_text("Approved")
    social.get_by_role("button", name="Edit").click()
    social.get_by_label("Text").fill("Show how the dough rises")
    social.get_by_role("button", name="Save").click()
    expect(social.get_by_role("status")).to_contain_text("In review")
    # The Social Media Manager may approve it, also their own change.
    social.get_by_role("button", name="Approve").click()
    expect(social.get_by_role("status")).to_contain_text("Approved")

    # 9. A newer strategy: the topics stay, approved ones too, and say so.
    before = read(admin, in_month)
    assert all(t["from_current_strategy"] for t in before)
    approve_strategy(manager, work)
    after = read(admin, in_month)
    assert [t | {"from_current_strategy": True} for t in after] == before
    assert not any(t["from_current_strategy"] for t in after)
    admin.goto(url)
    expect(admin.get_by_text("made from an older strategy")).to_be_visible()

    # 10. The Viewer only reads. The other company sees and changes nothing.
    topic = read(admin, url)
    version = {"version": topic["version"]}
    fields = ("planned_on", "kind", "title", "text", "reasoning")
    text = {name: topic[name] for name in fields}
    one = {"topics": [{"id": topic["id"]} | version]}
    changes = [
        ("PUT", url, version | text | {"title": "Stolen"}),
        ("POST", "/topics/decision", one | {"action": "approved"}),
        ("POST", f"{url}/rewrite", version),
    ]
    add = ("POST", "/topics", text)
    viewer = people["viewer"]
    viewer.goto(url)
    expect(viewer.get_by_text("This is not a real topic.")).to_be_visible()
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    for change in (start, add, *changes):
        assert call(viewer, *change)["status"] == 403, change
    for change in (("GET", url), *changes):
        assert call(rival, *change)["status"] == 404, change
    rival.goto(url)
    expect(rival.get_by_role("alert")).to_contain_text("Topic not found")
    assert read(rival, in_month) == read(rival, "/topics/plans") == []
    assert read(rival, "/topics/planning")["strategy_id"] is None
    assert read(admin, url) == topic

    # 11. The Super Admin has no access to topics at all.
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage6.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage6.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    reads = [("GET", path) for path in (in_month, url, "/topics/plans")]
    for change in (*reads, start, add, *changes):
        assert call(owner, *change)["status"] == 403, change

    # 12. The history and the audit log say who did what.
    seen = [(r["user_name"], r["action"]) for r in topic["reviews"]]
    assert seen == [
        ("Asha Admin", "revision_requested"),
        ("Asha Admin", "approved"),
        ("Test Social Media Manager", "approved"),
    ]
    admin.goto("/audit-log")
    for action, person, details in (
        ("Asked for topics", "Test Social Media Manager", "3 a week"),
        ("Asked for changes to a topic", "Asha Admin", ""),
        ("Asked the AI to write a topic again", "Test Social Media Manager", ""),
        ("Changed a topic", "Test Social Media Manager", "Sourdough on Sundays"),
        ("Approved a topic", "Asha Admin", "Sourdough on Sundays"),
    ):
        row = admin.get_by_role("row", name=action).filter(has_text=details)
        expect(row.filter(has_text=person).first).to_be_visible()
    assert "Say more about" not in call(admin, "GET", "/audit-log")["text"]
    assert "Sourdough" not in call(rival, "GET", "/audit-log")["text"]


def test_stage_7_from_start_to_end(new_page, test_engine, start_worker, site_storage):
    # 1. Two companies. The first has one person for every role.
    admin, rival, owner = new_page(), new_page(), new_page()
    register(admin, "Theta Bakery", "admin@stage7-bakery.example")
    register(rival, "Zeta Motors", "admin@stage7-motors.example")
    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@stage7-bakery.example", role)
    manager, social = people["marketing_manager"], people["social_media_manager"]
    viewer = people["viewer"]

    def read(page, path):
        answer = call(page, "GET", path)
        assert answer["status"] == 200, answer
        return json.loads(answer["text"])

    def work():
        """Waits until the real worker has nothing left to do."""
        for _ in range(180):
            month = next_month_of(manager)
            in_month = f"/contents?start={month}&end={month}"
            rows = [
                row
                for page in (manager, rival)
                for path in ("/research/market", "/strategies", in_month)
                for row in read(page, path)
            ]
            assert "failed" not in [row["status"] for row in rows], rows
            if not {"waiting", "running", "writing"} & {row["status"] for row in rows}:
                return
            time.sleep(1)
        raise AssertionError("The worker did not finish.")

    # 2. No content without an approved topic.
    start_worker()
    for page in (manager, rival):
        fill_in_profile(page)
        approve_strategy(page, work)
    month = next_month_of(manager)
    new = {"planned_on": month, "kind": "event", "title": "Holi", "text": "T"}
    added = call(social, "POST", "/topics", new | {"reasoning": "R"})
    open_topic = json.loads(added["text"])
    body = {"version": open_topic["version"], "platforms": ["x"]}
    refused = call(social, "POST", f"/topics/{open_topic['id']}/contents", body)
    assert refused["status"] == 409, refused
    topic = approve_topic(manager, title="Diwali sweets")
    url, page_url = f"/topics/{topic['id']}", f"/content/{topic['id']}"
    contents_url = f"{url}/contents"

    def by_platform(page=admin):
        return {c["platform"]: c for c in read(page, contents_url)}

    # 3. The Social Media Manager chooses all six platforms. The real worker
    # writes a separate draft for each one.
    open_from_menu(social, "Content")
    social.goto(f"/content?day={month}")
    social.get_by_role("link", name="Diwali sweets").click()
    names = ("LinkedIn", "Instagram", "Facebook", "X", "YouTube", "Pinterest")
    platforms = social.get_by_role("region", name="Platforms")
    for name in names:
        platforms.get_by_label(name, exact=True).check()
    platforms.get_by_role("button", name="Write content").click()
    boxes = {n: social.get_by_role("region", name=n, exact=True) for n in names}
    for name in names:
        status = boxes[name].get_by_role("status")
        expect(status).to_contain_text("Draft", timeout=180_000)
        expect(status).to_contain_text("Sample")
        expect(boxes[name]).to_contain_text(f"This is sample text for {name}")
    expect(platforms).to_have_count(0)  # nothing is left to choose
    work()
    written = by_platform()
    assert len(written) == 6
    assert all(c["is_sample"] and c["status"] == "draft" for c in written.values())

    # 4. A picture is chosen for one platform, and only that one uses it.
    files = social.get_by_role("region", name="Files")
    picture = social.screenshot(type="jpeg")
    files.get_by_label("Add pictures and videos").set_input_files(
        {"name": "sweets.jpg", "mimeType": "", "buffer": picture}
    )
    expect(files.get_by_role("listitem")).to_have_count(1)
    instagram, x = boxes["Instagram"], boxes["X"]
    expect(instagram).to_contain_text("A picture or video is missing.")
    instagram.get_by_label("sweets.jpg").check()
    expect(instagram).not_to_contain_text("Cannot be posted")
    media = read(admin, f"{url}/media")[0]
    now = by_platform()
    assert now["instagram"]["media_ids"] == [media["id"]]
    assert now["x"] == written["x"]
    removed = call(social, "DELETE", f"/media/{media['id']}")
    assert removed["status"] == 409
    stored = [p for p in site_storage.rglob("*") if p.is_file()]
    assert picture in [p.read_bytes() for p in stored]

    # 5. A text over the limit is saved, with a clear warning.
    x.get_by_role("button", name="Edit").click()
    x.get_by_label("Caption").fill("a" * 281)
    x.get_by_role("button", name="Save").click()
    expect(x).to_contain_text("Cannot be posted like this")
    admin.goto(f"/content?day={month}")
    expect(admin.get_by_text("X: Has problems")).to_be_visible()

    # 6. Two people edit the same text. The second one gets a warning.
    old = by_platform()["x"]
    edit = {"version": old["version"], "caption": "Sweets from our own oven"}
    x_url = f"/contents/{old['id']}"
    assert call(manager, "PUT", x_url, edit)["status"] == 200
    late = call(social, "PUT", x_url, edit | {"caption": "Too late"})
    assert late["status"] == 409

    # 7. The AI writes only that platform again. The old text stays.
    before = by_platform()
    social.reload()
    expect(x).to_contain_text("Sweets from our own oven")
    x.get_by_label("What should change?").fill("Say more about cardamom")
    x.get_by_role("button", name="Let the AI write it again").click()
    expect(x).to_contain_text("written again", timeout=120_000)
    work()
    now = by_platform()
    assert {k: v for k, v in now.items() if k != "x"} == {
        k: v for k, v in before.items() if k != "x"
    }
    (rewrite,) = read(admin, x_url)["rewrites"]
    assert rewrite["caption"] == "Sweets from our own oven"
    assert rewrite["comment"] == "Say more about cardamom"
    assert rewrite["user_name"] == "Test Social Media Manager"

    # 8. A platform is taken away. The others and the files stay.
    pinterest = boxes["Pinterest"]
    pinterest.get_by_role("button", name="Take away").click()
    pinterest.get_by_role("button", name="Yes").click()
    expect(pinterest).to_have_count(0)
    assert set(by_platform()) == set(now) - {"pinterest"}
    assert read(admin, f"{url}/media") == [media]

    # 9. The topic changes: its content stays and says so. Nothing new is
    # written before the topic is approved again.
    topic = read(manager, url)
    fields = ("version", "planned_on", "kind", "title", "text", "reasoning")
    text = {name: topic[name] for name in fields}
    changed = call(manager, "PUT", url, text | {"text": "Only sugar-free sweets"})
    assert changed["status"] == 200
    assert all(c["from_older_topic"] for c in by_platform().values())
    version = read(manager, url)["version"]
    more = {"version": version, "platforms": ["pinterest"]}
    assert call(social, "POST", contents_url, more)["status"] == 409
    decision = {"topics": [{"id": topic["id"], "version": version}]}
    decision |= {"action": "approved"}
    assert call(admin, "POST", "/topics/decision", decision)["status"] == 200
    social.reload()
    expect(x).to_contain_text("The topic was changed after this was written.")
    x.get_by_label("What should change?").fill("Follow the new topic")
    x.get_by_role("button", name="Let the AI write it again").click()
    expect(x).not_to_contain_text("The topic was changed", timeout=120_000)
    work()
    assert [k for k, c in by_platform().items() if not c["from_older_topic"]] == ["x"]

    # 10. The Viewer only reads. The other company sees and changes nothing.
    content = read(admin, x_url)
    everything = by_platform()
    version = {"version": content["version"]}
    file_url = f"/media/{media['id']}/file"
    topic_version = {"version": read(admin, url)["version"]}
    changes = [
        ("POST", contents_url, topic_version | {"platforms": ["pinterest"]}),
        ("POST", f"{url}/media?name=stolen.jpg", {}),
        ("PUT", x_url, version | {"caption": "Stolen"}),
        ("PUT", f"{x_url}/media", version | {"media_ids": [media["id"]]}),
        ("POST", f"{x_url}/rewrite", version | {"comment": "Stolen"}),
        ("DELETE", f"{x_url}?version={content['version']}", None),
        ("DELETE", f"/media/{media['id']}", None),
    ]
    reads = [("GET", p) for p in (contents_url, f"{url}/media", x_url, file_url)]
    viewer.goto(page_url)
    expect(viewer.get_by_role("region", name="X", exact=True)).to_be_visible()
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    shown = "image => image.decode().then(() => image.naturalWidth)"
    assert viewer.locator("main img").evaluate(shown) > 0
    for change in changes:
        assert call(viewer, *change)["status"] == 403, change
    for change in (*reads, *changes):
        assert call(rival, *change)["status"] == 404, change
    rival.goto(page_url)
    expect(rival.get_by_role("alert").first).to_contain_text("not found")
    in_month = f"/contents?start={month}&end={month}"
    assert read(rival, in_month) == []

    # The other company cannot use the picture for its own content either.
    theirs = approve_topic(rival, title="Test drive")
    body = {"version": theirs["version"] + 1, "platforms": ["x"]}
    asked = call(rival, "POST", f"/topics/{theirs['id']}/contents", body)
    assert asked["status"] == 202, asked
    work()
    (own,) = read(rival, in_month)
    body = {"version": own["version"], "media_ids": [media["id"]]}
    stolen = call(rival, "PUT", f"/contents/{own['id']}/media", body)
    assert stolen["status"] == 404, stolen
    assert read(rival, f"/contents/{own['id']}")["media_ids"] == []
    assert by_platform() == everything
    assert read(admin, x_url) == content

    # 11. The Super Admin has no access to content at all.
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage7.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage7.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    for change in (("GET", in_month), *reads, *changes):
        assert call(owner, *change)["status"] == 403, change

    # 12. A file that nobody uses any more is removed, also from the disk.
    social.reload()
    instagram.get_by_label("sweets.jpg").uncheck()
    expect(instagram).to_contain_text("A picture or video is missing.")
    files.get_by_role("button", name="Remove sweets.jpg").click()
    files.get_by_role("button", name="Yes").click()
    expect(files.get_by_role("listitem")).to_have_count(0)
    stored = [p for p in site_storage.rglob("*") if p.is_file()]
    assert picture not in [p.read_bytes() for p in stored]

    # 13. The audit log says who did what, without the texts.
    admin.goto("/audit-log")
    for action, person, details in (
        ("Asked for content", "Test Social Media Manager", "Pinterest"),
        ("Changed content", "Test Marketing Manager", "Diwali sweets, X"),
        ("Asked the AI to write content again", "Test Social Media Manager", "X"),
        ("Took away a platform", "Test Social Media Manager", "Pinterest"),
        ("Uploaded a picture or video", "Test Social Media Manager", "sweets.jpg"),
        ("Removed a picture or video", "Test Social Media Manager", "sweets.jpg"),
    ):
        row = admin.get_by_role("row", name=action).filter(has_text=details)
        expect(row.filter(has_text=person).first).to_be_visible()
    log = call(admin, "GET", "/audit-log")["text"]
    assert "cardamom" not in log and "our own oven" not in log
    assert "Diwali" not in call(rival, "GET", "/audit-log")["text"]


def test_stage_8_from_start_to_end(new_page, test_engine, start_worker):
    # 1. Two companies. The first has one person for every role.
    admin, rival, owner = new_page(), new_page(), new_page()
    register(admin, "Iota Bakery", "admin@stage8-bakery.example")
    register(rival, "Rho Motors", "admin@stage8-motors.example")
    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@stage8-bakery.example", role)
    manager, social = people["marketing_manager"], people["social_media_manager"]
    viewer = people["viewer"]

    def read(page, path):
        answer = call(page, "GET", path)
        assert answer["status"] == 200, answer
        return json.loads(answer["text"])

    def work():
        """Waits until the real worker has nothing left to do."""
        for _ in range(180):
            month = next_month_of(manager)
            rows = [
                row
                for path in (
                    "/research/market",
                    "/strategies",
                    f"/contents?start={month}&end={month}",
                )
                for row in read(manager, path)
            ]
            assert "failed" not in [row["status"] for row in rows], rows
            if not {"waiting", "running", "writing"} & {row["status"] for row in rows}:
                return
            time.sleep(1)
        raise AssertionError("The worker did not finish.")

    # 2. The real worker writes three drafts. The AI decides nothing.
    start_worker()
    fill_in_profile(manager)
    approve_strategy(manager, work)
    topic = approve_topic(manager, title="Diwali sweets")
    url, page_url = f"/topics/{topic['id']}", f"/content/{topic['id']}"
    chosen = {
        "version": topic["version"] + 1,
        "platforms": ["linkedin", "facebook", "x", "youtube"],
    }
    assert call(social, "POST", f"{url}/contents", chosen)["status"] == 202
    work()

    def by_platform(page=admin):
        return {c["platform"]: c for c in read(page, f"{url}/contents")}

    def decision(contents, action, comment=None):
        keys = ("id", "version", "topic_version")
        chosen = [{key: c[key] for key in keys} for c in contents]
        body = {"contents": chosen, "action": action, "comment": comment}
        return ("POST", "/contents/decision", body)

    written = by_platform()
    assert {c["status"] for c in written.values()} == {"draft"}
    # A draft cannot be approved without a review, and a problem stops it.
    refused = call(manager, *decision([written["x"]], "approved"))
    assert refused["status"] == 409
    youtube = written["youtube"]
    body = {"version": youtube["version"]}
    refused = call(social, "POST", f"/contents/{youtube['id']}/submit", body)
    assert refused["status"] == 409
    assert "A video is missing" in refused["text"]

    # 3. The Social Media Manager sends three platforms to review.
    social.goto(page_url)
    boxes = {
        name: social.get_by_role("region", name=name, exact=True)
        for name in ("LinkedIn", "Facebook", "X")
    }
    for box in boxes.values():
        box.get_by_role("button", name="Send to review").click()
        expect(box.get_by_role("status")).to_contain_text("In review")

    # 4. The manager asks for changes to one. The AI follows the comment.
    manager.goto(page_url)
    x = manager.get_by_role("region", name="X", exact=True)
    x.get_by_label("Comment").fill("Say more about cardamom")
    x.get_by_role("button", name="Ask for changes").click()
    expect(x.get_by_role("status")).to_contain_text("Changes requested")
    before = by_platform()
    social.reload()
    expect(boxes["X"]).to_contain_text("Say more about cardamom")
    boxes["X"].get_by_role("button", name="Let the AI write it again").click()
    expect(boxes["X"]).to_contain_text("written again", timeout=120_000)
    expect(boxes["X"].get_by_role("status")).to_contain_text("Draft")
    now = by_platform()
    assert all(now[name] == before[name] for name in ("linkedin", "facebook"))

    # 5. Somebody who still has the old text on the screen cannot approve it.
    boxes["X"].get_by_role("button", name="Send to review").click()
    expect(boxes["X"].get_by_role("status")).to_contain_text("In review")
    manager.reload()
    approve = x.get_by_role("button", name="Approve")
    expect(approve).to_be_visible()
    old = by_platform()["x"]
    boxes["X"].get_by_role("button", name="Edit").click()
    boxes["X"].get_by_label("Caption").fill("Sweets from our own oven")
    boxes["X"].get_by_role("button", name="Save").click()
    expect(boxes["X"].get_by_role("status")).to_contain_text("Draft")
    boxes["X"].get_by_role("button", name="Send to review").click()
    expect(boxes["X"].get_by_role("status")).to_contain_text("In review")
    approve.click()
    expect(x.get_by_role("alert")).to_contain_text("Someone else changed this")
    expect(x).to_contain_text("Sweets from our own oven")

    # 6. Several together: all or none.
    now = by_platform()
    both = decision([now["linkedin"], old], "approved")
    assert call(manager, *both)["status"] == 409
    assert by_platform() == now
    manager.goto(f"/content?day={topic['planned_on']}")
    review = manager.get_by_role("region", name="To review")
    expect(review.get_by_role("listitem")).to_have_count(3)
    review.get_by_label("Choose Diwali sweets, X").check()
    review.get_by_label("Choose Diwali sweets, LinkedIn").check()
    review.get_by_role("button", name="Approve chosen").click()
    expect(review.get_by_role("listitem")).to_have_count(1)
    expect(manager.get_by_text("X: Approved")).to_be_visible()

    # 7. The Social Media Manager may reject too. That closes it.
    social.reload()
    facebook = boxes["Facebook"]
    facebook.get_by_role("button", name="Reject").click()
    facebook.get_by_role("button", name="Yes").click()
    expect(facebook.get_by_role("status")).to_contain_text("Rejected")
    expect(facebook.get_by_role("button")).to_have_count(0)

    def approved():
        """What Stage 9 may post, as the program itself sees it."""
        with CompanySession(test_engine) as db:
            db.enter_company(company_id)
            return {str(c.platform) for c in db.scalars(approved_contents())}

    with test_engine.connect() as connection:
        found = select(Company.id).where(Company.name == "Iota Bakery")
        company_id = connection.scalar(found)
    assert approved() == {"linkedin", "x"}

    # 8. Changing approved content ends its approval, and only its own.
    boxes["LinkedIn"].get_by_role("button", name="Edit").click()
    boxes["LinkedIn"].get_by_label("Caption").fill("A new text")
    boxes["LinkedIn"].get_by_role("button", name="Save").click()
    expect(boxes["LinkedIn"].get_by_role("status")).to_contain_text("Draft")
    assert approved() == {"x"}

    # 9. A changed topic ends the approval, until both are approved again.
    now = read(manager, url)
    fields = ("version", "planned_on", "kind", "title", "text", "reasoning")
    text = {name: now[name] for name in fields} | {"text": "Only sugar-free sweets"}
    changed = json.loads(call(manager, "PUT", url, text)["text"])
    assert approved() == set()
    again = {"topics": [{k: changed[k] for k in ("id", "version")}]}
    again |= {"action": "approved"}
    assert call(admin, "POST", "/topics/decision", again)["status"] == 200
    assert approved() == set()
    admin.goto(page_url)
    own = admin.get_by_role("region", name="X", exact=True)
    expect(own).to_contain_text("The approval does not count any more.")
    own.get_by_role("button", name="Send to review").click()
    own.get_by_role("button", name="Approve").click()  # also their own request
    expect(own.get_by_role("status")).to_contain_text("Approved")
    assert approved() == {"x"}

    # 10. The Viewer only reads. The other company sees and changes nothing.
    everything = by_platform()
    content = everything["x"]
    linkedin = everything["linkedin"]
    submit = f"/contents/{linkedin['id']}/submit"
    changes = [
        ("POST", submit, {"version": linkedin["version"]}),
        *(decision([content], a, "Stolen") for a in ("approved", "rejected")),
        ("PUT", f"/contents/{content['id']}", {"version": 1, "caption": "Stolen"}),
    ]
    viewer.goto(page_url)
    expect(viewer.get_by_role("region", name="X", exact=True)).to_be_visible()
    expect(viewer.get_by_role("main").get_by_role("button")).to_have_count(0)
    for change in changes:
        assert call(viewer, *change)["status"] == 403, change
        assert call(rival, *change)["status"] == 404, change
    assert call(rival, "GET", f"/contents/{content['id']}")["status"] == 404

    # 11. The Super Admin has no access to content at all.
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage8.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage8.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    for change in changes:
        assert call(owner, *change)["status"] == 403, change
    assert by_platform() == everything

    # 12. The history and the audit log say who did what.
    reviews = read(viewer, f"/contents/{content['id']}")["reviews"]
    social_name, manager_name = "Test Social Media Manager", "Test Marketing Manager"
    assert [(r["user_name"], r["action"]) for r in reviews] == [
        (social_name, "submitted"),
        (manager_name, "revision_requested"),
        (social_name, "submitted"),
        (social_name, "submitted"),
        (manager_name, "approved"),
        ("Asha Admin", "submitted"),
        ("Asha Admin", "approved"),
    ]
    admin.goto("/audit-log")
    for action, person, details in (
        ("Sent content to review", social_name, "Diwali sweets, Facebook"),
        ("Asked for changes to content", manager_name, "Diwali sweets, X"),
        ("Approved content", manager_name, "Diwali sweets, LinkedIn"),
        ("Rejected content", social_name, "Diwali sweets, Facebook"),
    ):
        row = admin.get_by_role("row", name=action).filter(has_text=details)
        expect(row.filter(has_text=person).first).to_be_visible()
    assert "cardamom" not in call(admin, "GET", "/audit-log")["text"]
    assert "Diwali" not in call(rival, "GET", "/audit-log")["text"]


def test_stage_9_from_start_to_end(new_page, test_engine, start_worker):
    # 1. Two companies. The first has one person for every role.
    admin, rival, owner = new_page(), new_page(), new_page()
    register(admin, "Kappa Bakery", "admin@stage9-bakery.example")
    register(rival, "Sigma Motors", "admin@stage9-motors.example")
    people = {}
    for role in ("marketing_manager", "social_media_manager", "viewer"):
        people[role] = new_page()
        invite(admin, people[role], f"{role}@stage9-bakery.example", role)
    manager, social = people["marketing_manager"], people["social_media_manager"]
    viewer = people["viewer"]

    def read(page, path):
        answer = call(page, "GET", path)
        assert answer["status"] == 200, answer
        return json.loads(answer["text"])

    def wait_for(check):
        """Waits until the real worker has done something."""
        for _ in range(180):
            if done := check():
                return done
            time.sleep(1)
        raise AssertionError("The worker did not finish.")

    def work():
        def is_finished():
            month = next_month_of(manager)
            paths = ("/research/market", "/strategies")
            paths += (f"/contents?start={month}&end={month}",)
            states = {row["status"] for path in paths for row in read(manager, path)}
            assert "failed" not in states
            return not {"waiting", "running", "writing"} & states

        wait_for(is_finished)

    def post_of(content, *states):
        """Its post, as soon as it has one of these states."""

        def find():
            post = read(viewer, f"/contents/{content['id']}")["post"]
            return post if post and post["status"] in states else None

        return wait_for(find)

    # 2. The Social Media Manager connects accounts. The Marketing Manager cannot.
    start_worker()
    name = {"name": "Kappa Page"}
    platforms = ["linkedin", "facebook", "x"]
    for platform in platforms:
        path = f"/accounts/{platform}/connect"
        assert call(manager, "POST", path, name)["status"] == 403
        assert call(social, "POST", path, name)["status"] == 200

    # 3. Only approved content can be posted.
    fill_in_profile(manager)
    approve_strategy(manager, work)
    draft_topic = approve_topic(manager, title="Only a draft")
    body = {"version": draft_topic["version"] + 1, "platforms": ["x"]}
    path = f"/topics/{draft_topic['id']}/contents"
    assert call(social, "POST", path, body)["status"] == 202
    work()
    [draft] = read(social, path)
    refused = call(
        social, "POST", f"/contents/{draft['id']}/post", {"version": draft["version"]}
    )
    assert refused["status"] == 409 and "Approve it first" in refused["text"]
    topic = approve_topic(manager, title="Diwali sweets")
    made = approve_content(manager, work, topic, platforms)
    linkedin, facebook, x = (made[platform] for platform in platforms)

    def schedule(page, content, at=None):
        body = {"version": content["version"], "at": at}
        return call(page, "POST", f"/contents/{content['id']}/post", body)

    # 4. The real worker posts at the right time, not before, and only once.
    zone = ZoneInfo("Asia/Kolkata")  # the time zone of a new company
    at = (datetime.now(zone) + timedelta(seconds=12)).replace(microsecond=0)
    answer = schedule(social, linkedin, at.replace(tzinfo=None).isoformat())
    assert answer["status"] == 201, answer
    assert schedule(manager, linkedin)["status"] == 409  # planned already
    done = post_of(linkedin, "published")
    assert (done["is_mock"], done["url"]) == (True, None)
    published = datetime.fromisoformat(done["published_local"])
    assert at.replace(tzinfo=None) <= published
    assert published < at.replace(tzinfo=None) + timedelta(seconds=60)
    assert linkedin["caption"] in done["text"]
    # Published content is closed.
    for change in (
        ("PUT", f"/contents/{linkedin['id']}", {"version": linkedin["version"]}),
        ("POST", f"/contents/{linkedin['id']}/post", {"version": linkedin["version"]}),
        ("POST", f"/posts/{done['id']}/cancel", {"version": done["version"]}),
    ):
        assert call(manager, *change)["status"] == 409, change

    # 5. Without its account a post fails, and says why. Then a person tries again.
    [account] = [a for a in read(social, "/accounts") if a["platform"] == "facebook"]
    assert schedule(social, facebook, f"{topic['planned_on']}T10:00")["status"] == 201
    body = {"version": account["version"]}
    assert call(social, "POST", "/accounts/facebook/disconnect", body)["status"] == 200
    planned = post_of(facebook, "scheduled")
    social.goto("/publishing")
    row = social.get_by_role("listitem", name="Diwali sweets, Facebook")
    row.get_by_role("button", name="Publish now").click()
    row.get_by_role("button", name="Yes").click()
    expect(row.get_by_role("alert")).to_contain_text("Connect an account")
    with test_engine.begin() as connection:  # its time has come
        due = update(Post).where(Post.id == planned["id"])
        connection.execute(due.values(scheduled_at=utc_now()))
    post_of(facebook, "failed")
    attention = social.get_by_role("region", name="Needs your decision")
    expect(attention).to_contain_text("The account is not connected any more")
    assert call(admin, "POST", "/accounts/facebook/connect", name)["status"] == 200
    row.get_by_role("button", name="Try again now").click()
    row.get_by_role("button", name="Yes").click()
    history = social.get_by_role("region", name="History")
    expect(history).to_contain_text("Diwali sweets, Facebook", timeout=60_000)

    # 6. Missed: the worker did not run in time, so nothing is sent.
    assert schedule(manager, x, f"{topic['planned_on']}T10:00")["status"] == 201
    make_late(test_engine, x["id"])
    missed = post_of(x, "missed")
    assert missed["text"] is None and missed["published_local"] is None

    # 7. A changed topic ends the approval, also for what is planned already.
    later = {"version": missed["version"], "at": f"{topic['planned_on']}T11:00"}
    moved = call(manager, "PUT", f"/posts/{missed['id']}", later)
    assert moved["status"] == 200, moved
    topic_url = f"/topics/{topic['id']}"
    now = read(manager, topic_url)
    fields = ("version", "planned_on", "kind", "title", "text", "reasoning")
    text = {name: now[name] for name in fields} | {"text": "Only sugar-free sweets"}
    assert call(manager, "PUT", topic_url, text)["status"] == 200
    with test_engine.begin() as connection:
        due = update(Post).where(Post.id == missed["id"])
        connection.execute(due.values(scheduled_at=utc_now()))
    failed = post_of(x, "failed")
    assert "approval does not count" in failed["error"]
    again = {"version": failed["version"], "at": None}
    assert call(manager, "PUT", f"/posts/{failed['id']}", again)["status"] == 409

    # 8. The Viewer only reads. The other company sees and changes nothing.
    month = topic["planned_on"]
    calendar = f"/calendar?start={month}&end={month}"
    before = read(viewer, "/posts?group=history"), read(viewer, "/posts?group=attention")
    changes = [
        ("POST", f"/contents/{x['id']}/post", {"version": x["version"]}),
        ("PUT", f"/posts/{failed['id']}", again),
        ("POST", f"/posts/{failed['id']}/cancel", {"version": failed["version"]}),
    ]
    for change in changes:
        assert call(viewer, *change)["status"] == 403, change
        assert call(rival, *change)["status"] == 404, change
    account = ("POST", "/accounts/x/disconnect", {"version": 1})
    assert call(viewer, *account)["status"] == 403
    assert call(rival, *account)["status"] == 404
    for group in ("attention", "upcoming", "history"):
        assert read(rival, f"/posts?group={group}") == []
    assert read(rival, calendar) == []
    assert not any(row["is_connected"] for row in read(rival, "/accounts"))
    assert "Kappa" not in call(rival, "GET", "/accounts")["text"]

    # 9. The Super Admin has no access at all.
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage9.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage9.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    reads = ("/accounts", "/posts?group=history", calendar)
    for change in (*changes, account, *(("GET", path) for path in reads)):
        assert call(owner, *change)["status"] == 403, change
    after = read(viewer, "/posts?group=history"), read(viewer, "/posts?group=attention")
    assert after == before

    # 10. A person closes the last one, and the audit log tells the story.
    social.goto("/publishing")
    row = attention.get_by_role("listitem", name="Diwali sweets, X")
    row.get_by_role("button", name="Cancel post").click()
    row.get_by_role("button", name="Yes").click()
    expect(attention).to_have_count(0)
    assert len(read(viewer, "/posts?group=history")) == 3
    admin.goto("/audit-log")
    for action, details in (
        ("Connected a social account", "Kappa Page"),
        ("Disconnected a social account", "Kappa Page, Facebook"),
        ("Scheduled a post", "Diwali sweets, LinkedIn"),
        ("Published", "Diwali sweets, LinkedIn"),
        ("Publishing did not work", "Diwali sweets, Facebook"),
        ("Missed the time of a post", "Diwali sweets, X"),
        ("Cancelled a post", "Diwali sweets, X"),
    ):
        row = admin.get_by_role("row", name=action).filter(has_text=details)
        expect(row.first).to_be_visible()
    assert "Diwali" not in call(rival, "GET", "/audit-log")["text"]


def test_stage_10_from_start_to_end(new_page, work, test_engine):
    admin, social, viewer = new_page(), new_page(), new_page()
    rival, owner = new_page(), new_page()
    register(admin, "Lambda Bakery", "admin@stage10-bakery.example")
    register(rival, "Tau Motors", "admin@stage10-motors.example")
    invite(admin, social, "social@stage10-bakery.example", "social_media_manager")
    invite(admin, viewer, "viewer@stage10-bakery.example", "viewer")

    # 1. A new company sees an empty overview, and no made-up numbers.
    admin.goto("/")
    open_company_details(admin)
    area = admin.get_by_role("region", name="Overview").get_by_role("link")
    expect(area).to_have_count(8)
    expect(area.filter(has_text="Market")).to_contain_text("No research yet")
    expect(area.filter(has_text="Strategy")).to_contain_text("None approved yet")
    expect(area.filter(has_text="Social accounts")).to_contain_text("0 of 6 connected")
    expect(admin.get_by_role("region", name="Waiting for you")).to_have_count(0)
    open_from_menu(admin, "Analytics")
    expect(admin.get_by_text("There are no performance numbers yet")).to_be_visible()
    expect(admin.get_by_text("Nothing was published in this time.")).to_be_visible()

    # 2. After some work the overview shows where everything stands.
    fill_in_profile(admin)
    approve_strategy(admin, work)
    topic = approve_topic(admin, title="Diwali sweets")
    made = approve_content(admin, work, topic, ["linkedin", "facebook", "x"])
    for platform in made:
        path = f"/accounts/{platform}/connect"
        assert call(social, "POST", path, {"name": "Page"})["status"] == 200

    def post(platform, at=None):
        content = made[platform]
        body = {"version": content["version"], "at": at}
        answer = call(social, "POST", f"/contents/{content['id']}/post", body)
        assert answer["status"] == 201, answer

    def publish():
        publisher.publish_due(test_engine, nullcontext(True))

    post("linkedin")
    post("facebook")
    publish()
    post("x", f"{topic['planned_on']}T10:00")
    waiting = {"planned_on": topic["planned_on"], "kind": "event", "title": "Holi"}
    waiting |= {"text": "T", "reasoning": "R"}
    assert call(social, "POST", "/topics", waiting)["status"] == 201
    admin.goto("/")
    open_company_details(admin)
    expect(area.filter(has_text="Market")).to_contain_text("Sample")
    expect(area.filter(has_text="Social accounts")).to_contain_text("3 of 6 connected")
    expect(area.filter(has_text="Published")).to_contain_text("0 real, 2 mock")
    following = admin.get_by_role("region", name="Next posts").get_by_role("listitem")
    expect(following).to_have_count(1)
    expect(following).to_contain_text("Diwali sweets, X")
    last = admin.get_by_role("region", name="Last published").get_by_role("listitem")
    expect(last).to_have_count(2)
    expect(last.first).to_contain_text("Mock")

    # 3. The link opens the month in which the topic waits.
    todo = admin.get_by_role("region", name="Waiting for you")
    expect(todo.get_by_role("listitem")).to_have_count(1)
    todo.get_by_role("link", name="Open: Topics to review").click()
    expect(admin.get_by_role("link", name="Holi").first).to_be_visible()
    # The Viewer decides nothing, but sees the same overview.
    viewer.goto("/")
    open_company_details(viewer)
    expect(viewer.get_by_role("region", name="Overview")).to_contain_text("2 mock")
    expect(viewer.get_by_role("region", name="Waiting for you")).to_have_count(0)

    # 4. Mocks have no numbers, and the page says why.
    viewer.goto("/analytics")
    expect(viewer.get_by_text("The 2 posts in this time were mocks")).to_be_visible()
    row = viewer.get_by_role("row").filter(has_text="LinkedIn")
    expect(row.get_by_role("cell", name="No data")).to_have_count(5)
    expect(row.get_by_role("cell", name="Not offered")).to_have_count(1)

    # 5. Real numbers, as Stage 12 will store them. Zero is not the same as unknown.
    with test_engine.begin() as connection:
        found = select(Post.id, Post.company_id).where(
            Post.content_id == made["linkedin"]["id"]
        )
        post_id, company_id = connection.execute(found).one()
        real = update(Post).where(Post.id == post_id).values(is_mock=False)
        connection.execute(real)
        for metric, value in ((Metric.VIEWS, 1234), (Metric.LIKES, 0)):
            values = {"post_id": post_id, "company_id": company_id}
            values |= {"metric": metric, "value": value, "measured_at": utc_now()}
            connection.execute(insert(PostMetric).values(values))
    viewer.reload()
    expect(row.get_by_role("cell", name="1,234")).to_be_visible()
    expect(row.get_by_role("cell", name="0", exact=True)).to_have_count(2)
    expect(row.get_by_role("cell", name="No data")).to_have_count(3)
    published = viewer.get_by_role("region", name="Published posts")
    expect(published).to_contain_text("Views: 1,234, Likes: 0")
    expect(published).to_contain_text("never on a real platform")
    viewer.get_by_label("Time").select_option("365")
    expect(row.get_by_role("cell", name="1,234")).to_be_visible()

    # 6. The other company sees nothing of it, and the Super Admin has no access.
    for path in ("/dashboard", "/analytics?days=365"):
        text = call(rival, "GET", path)["text"]
        assert "Diwali" not in text and "1234" not in text
    with CompanySession(test_engine) as db:
        manage.create_super_admin(db, "owner@stage10.example", "Olga Owner", PASSWORD)
    owner.goto("/login")
    sign_in(owner, "owner@stage10.example")
    expect(owner.get_by_role("heading", name="Welcome")).to_be_visible()
    expect(owner.get_by_role("region", name="Overview")).to_have_count(0)
    for path in ("/dashboard", "/analytics"):
        assert call(owner, "GET", path)["status"] == 403


def test_settings_pages(new_page):
    admin, viewer = new_page(), new_page()
    register(admin, "Settings Bakery", "admin@settings.example")
    invite(admin, viewer, "viewer@settings.example", "viewer")

    # 1. Everybody can change their own name.
    viewer.goto("/account")
    viewer.get_by_label("Your full name").fill("Vera Viewer")
    viewer.get_by_role("button", name="Save").click()
    expect(viewer.get_by_text("Saved")).to_be_visible()
    expect(viewer.get_by_role("link", name="Vera Viewer")).to_be_visible()

    # 2. Light or dark stays after loading the page again.
    def background(page):
        return page.evaluate("getComputedStyle(document.documentElement).backgroundColor")

    viewer.emulate_media(color_scheme="light")
    light = background(viewer)
    viewer.get_by_label("Appearance").select_option("dark")
    dark = background(viewer)
    assert dark != light
    viewer.reload()
    expect(viewer.get_by_label("Appearance")).to_have_value("dark")
    assert background(viewer) == dark
    viewer.get_by_label("Appearance").select_option("auto")
    assert background(viewer) == light
    viewer.emulate_media(color_scheme="dark")
    assert background(viewer) == dark

    # 3. The admin sees what is real, and what each role may do.
    open_from_menu(admin, "Company settings")
    connections = admin.get_by_role("region", name="Connections")
    expect(connections.get_by_text("Mock", exact=True)).to_have_count(2)
    open_from_menu(admin, "Team")
    admin.get_by_text("What each role may do").click()
    row = admin.get_by_role("row").filter(has_text="Connect social accounts")
    expect(row.get_by_role("cell")).to_have_text(["Yes", "No", "Yes", "No"])


def test_the_whole_workflow(new_page, test_engine, start_worker, tmp_path):
    """One company from its registration to its dashboard, with the real worker."""
    admin = new_page()
    register(admin, "Whole Sweets", "admin@whole.example")

    def read(path):
        answer = call(admin, "GET", path)
        assert answer["status"] == 200, answer
        return json.loads(answer["text"])

    def send(method, path, body, status=200):
        answer = call(admin, method, path, body)
        assert answer["status"] == status, answer
        return json.loads(answer["text"])

    def wait_for(path, *states):
        """Asks again until everything at this address has one of the states."""
        for _ in range(240):
            rows = read(path)
            rows = rows if isinstance(rows, list) else [rows]
            found = {row["status"] for row in rows}
            assert "failed" not in found, rows
            if rows and found <= set(states):
                return rows
            time.sleep(1)
        raise AssertionError(f"{path} was not finished")

    # Profile and knowledge
    fill_in_profile(admin)
    prices = tmp_path / "omega.txt"
    prices.write_text("Omega sells a box of laddoos for 500 rupees.")
    open_from_menu(admin, "Documents")
    admin.get_by_label("Add documents").set_input_files(prices)
    expect(admin.locator("tbody tr")).to_contain_text("Waiting to be read")
    worker_program = start_worker()
    wait_for("/documents", "ready")
    found = ask(admin, "How much are laddoos?")
    expect(found.get_by_text("500 rupees")).to_be_visible()

    # Market and competitors
    send("POST", "/research/market", {"period": "month"}, 202)
    send("POST", "/research/suggestions", None, 202)
    wait_for("/research/market", "ready")
    wait_for("/research/suggestions", "ready")
    suggestion = read("/competitors")[0]
    body = {"version": suggestion["version"]}
    send("POST", f"/competitors/{suggestion['id']}/confirm", body)
    path = f"/research/competitors/{suggestion['id']}"
    send("POST", path, None, 202)
    wait_for(path, "ready")

    # Strategy, and its approval
    path = f"/strategies/{send('POST', '/strategies', {'months': 3}, 202)['id']}"
    [strategy] = wait_for(path, "draft")
    assert {item["section"] for item in strategy["items"]} >= {"growth", "campaign"}
    month = next_month_of(admin)
    plan = {"month": month, "per_week": 2}
    refused = call(admin, "POST", "/topics/plans", plan)
    assert refused["status"] == 409  # no topics before the approval
    strategy = send("POST", f"{path}/submit", {"version": strategy["version"]})
    body = {"version": strategy["version"], "action": "approved"}
    send("POST", f"{path}/decision", body)

    # Topics, and their approval
    send("POST", "/topics/plans", plan, 202)
    wait_for("/topics/plans", "ready")
    end = (date.fromisoformat(month) + timedelta(days=27)).isoformat()
    topics = read(f"/topics?start={month}&end={end}")
    assert len(topics) >= 6 and {t["status"] for t in topics} == {"in_review"}
    body = {"platforms": ["linkedin", "x"], "version": topics[0]["version"]}
    contents = f"/topics/{topics[0]['id']}/contents"
    assert call(admin, "POST", contents, body)["status"] == 409  # not approved
    chosen = [{"id": t["id"], "version": t["version"]} for t in topics[:3]]
    send("POST", "/topics/decision", {"topics": chosen, "action": "approved"})

    # Content, and its approval
    approved = approve_content(
        admin, lambda: wait_for(contents, "draft"), topics[0], ["linkedin", "x"]
    )

    # Publishing. The worker stops, and the plan is still there when it returns.
    for platform in approved:
        send("POST", f"/accounts/{platform}/connect", {"name": "Omega"})
    worker_program.terminate()
    worker_program.wait(10)
    linkedin, x = approved["linkedin"], approved["x"]
    for content in (linkedin, x):
        body = {"version": content["version"]}
        send("POST", f"/contents/{content['id']}/post", body, 201)
    with test_engine.begin() as connection:
        # The program stopped while the platform was being asked.
        stopped = update(Post).where(Post.content_id == x["id"])
        connection.execute(stopped.values(status="publishing"))
    time.sleep(2)
    assert len(read("/posts?group=upcoming")) == 2
    start_worker()
    for _ in range(60):
        if not read("/posts?group=upcoming"):
            break
        time.sleep(1)
    [published] = read("/posts?group=history")
    assert (published["platform"], published["status"]) == ("linkedin", "published")
    # Nobody knows whether this one was posted, so it is not posted again.
    [uncertain] = read("/posts?group=attention")
    assert uncertain["platform"] == "x" and uncertain["is_uncertain"]

    # Dashboard and analytics
    admin.goto("/")
    open_company_details(admin)
    overview = admin.get_by_role("region", name="Overview")
    expect(overview).to_contain_text("0 real, 1 mock")
    expect(overview).to_contain_text("1 confirmed")
    todo = admin.get_by_role("region", name="Waiting for you")
    expect(todo).to_contain_text("Posts that did not work: 1")
    admin.goto("/analytics")
    expect(admin.get_by_text("There are no performance numbers yet")).to_be_visible()


def test_a_whole_week_at_once(new_page, test_engine, site_storage, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", site_storage)
    admin = new_page()
    register(admin, "Week Bakery", "admin@week.example")
    open_from_menu(admin, "My week")
    expect(admin.get_by_text("First connect an account")).to_be_visible()
    fill_in_profile(admin)
    for platform in ("facebook", "instagram"):
        path = f"/accounts/{platform}/connect"
        assert call(admin, "POST", path, {"name": "Week Page"})["status"] == 200
    for number in range(1, 5):
        idea = {"title": f"Collected {number}", "text": f"Our bread number {number}."}
        assert call(admin, "POST", "/ideas/saved", idea)["status"] == 201

    # 1. Three ready posts, each on its own day.
    admin.goto("/week")
    admin.get_by_role("radio", name="3 posts").check()
    admin.get_by_role("button", name="Prepare 3 posts").click()
    posts = admin.get_by_role("list", name="Ready posts").locator("> li")
    first, second, third = (
        admin.get_by_role("listitem", name=f"Post {n}", exact=True) for n in (1, 2, 3)
    )
    expect(posts).to_have_count(3)
    expect(third.get_by_role("status").first).to_contain_text("Your decision")
    expect(first).to_contain_text("Our bread number 1.")
    days = {post.get_by_role("heading").inner_text() for post in posts.all()}
    assert len(days) == 3
    plan = admin.get_by_role("button", name=re.compile("^Schedule"))
    expect(plan).to_be_disabled()

    # 2. Instagram needs a picture, so it cannot be selected without it.
    expect(first).to_contain_text("Instagram: A picture or video is missing.")
    select = first.get_by_role("button", name="Select", exact=True)
    expect(select).to_be_disabled()
    first.get_by_role("button", name="Change or add a picture").click()
    picture = {"name": "a.jpg", "mimeType": "image/jpeg", "buffer": b"\xff\xd8\xff\xe0 x"}
    first.get_by_label("Add a picture").set_input_files(picture)
    first.get_by_label("Title").fill("My own title")
    expect(select).to_be_enabled()
    select.click()
    expect(first.get_by_role("status").first).to_contain_text("Selected")
    expect(first).to_contain_text("My own title")
    expect(plan).to_have_text("Schedule 1 selected post")

    # 3. A changed post must be selected again.
    first.get_by_role("button", name="Change or add a picture").click()
    first.get_by_label("Title").fill("Another title")
    expect(plan).to_be_disabled()
    select.click()

    # 4. Another topic for the second one, only for Facebook. The third is refused.
    second.get_by_role("button", name="Another topic").click()
    expect(second).to_contain_text("Our bread number 4.")
    second.get_by_role("button", name="Change or add a picture").click()
    second.get_by_role("checkbox", name="Instagram").uncheck()
    second.get_by_role("button", name="Select", exact=True).click()
    third.get_by_role("button", name="Reject").click()
    expect(posts).to_have_count(2)

    # 5. One button plans them all, and nothing else.
    expect(plan).to_have_text("Schedule 2 selected posts")
    plan.click()
    expect(admin.get_by_text("2 posts are scheduled")).to_be_visible()
    made = json.loads(call(admin, "GET", "/posts?group=upcoming")["text"])
    assert sorted(post["platform"] for post in made) == [
        "facebook",
        "facebook",
        "instagram",
    ]
    assert {post["status"] for post in made} == {"scheduled"}
    # Topics that were used or refused do not fill My topics. The others stay.
    left = json.loads(call(admin, "GET", "/ideas/saved")["text"])
    assert [idea["title"] for idea in left] == ["Collected 3", "Collected 2"]


# Too long for one post, so that there are two.
BREAD = f"It is dark and {'very ' * 50}soft.\nWe bake it {'slowly ' * 40}at seven."


def test_several_posts_about_one_topic(new_page, test_engine, site_storage, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", site_storage)
    admin = new_page()
    register(admin, "Many Bakery", "admin@many.example")
    fill_in_profile(admin)
    path = "/accounts/facebook/connect"
    assert call(admin, "POST", path, {"name": "Many Page"})["status"] == 200
    idea = {"title": "Our rye bread", "text": BREAD}
    for values in (idea, {"title": "Left alone", "text": "Another one."}):
        assert call(admin, "POST", "/ideas/saved", values)["status"] == 201

    # 1. Three are asked for, but the own text has only two different ones.
    admin.goto("/ideas")
    row = admin.get_by_role("region", name="My topics").get_by_role(
        "listitem", name="Our rye bread"
    )
    row.get_by_role("link", name="Several posts").click()
    expect(admin.get_by_role("checkbox", name="Our rye bread")).to_be_checked()
    expect(admin.get_by_role("checkbox", name="Left alone")).not_to_be_checked()
    admin.get_by_label("A topic of your own").fill("Typed topic")
    admin.get_by_role("radio", name="5 posts").check()
    expect(admin.get_by_role("button", name="Prepare 10 posts")).to_be_enabled()
    admin.get_by_role("checkbox", name="Left alone").check()
    expect(admin.get_by_text("At most 14 are possible")).to_be_visible()
    admin.get_by_role("checkbox", name="Left alone").uncheck()
    admin.get_by_label("A topic of your own").fill("")
    admin.get_by_role("radio", name="3 posts").check()
    admin.get_by_role("button", name="Prepare 3 posts").click()
    posts = admin.get_by_role("list", name="Ready posts").locator("> li")
    expect(admin.get_by_text("fewer posts than you asked for")).to_be_visible()
    expect(posts).to_have_count(2)
    expect(posts.nth(0)).to_contain_text("It is dark and")
    expect(posts.nth(1)).to_contain_text("We bake it slowly")

    # 2. Only the selected one is scheduled, and the topic stays for the other one.
    plan = admin.get_by_role("button", name=re.compile("^Schedule"))
    posts.nth(1).get_by_role("button", name="Select", exact=True).click()
    expect(plan).to_have_text("Schedule 1 selected post")
    plan.click()
    expect(admin.get_by_text("1 post is scheduled")).to_be_visible()
    assert len(json.loads(call(admin, "GET", "/posts?group=upcoming")["text"])) == 1
    titles = [i["title"] for i in json.loads(call(admin, "GET", "/ideas/saved")["text"])]
    assert titles == ["Left alone", "Our rye bread"]
    posts.nth(0).get_by_role("button", name="Reject").click()
    expect(posts).to_have_count(1)


def test_five_titles_for_each_topic(new_page, test_engine, site_storage, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", site_storage)
    admin = new_page()
    register(admin, "Title Bakery", "admin@titles.example")
    fill_in_profile(admin)
    path = "/accounts/facebook/connect"
    assert call(admin, "POST", path, {"name": "Title Page"})["status"] == 200
    text = "Dark and soft. Baked at seven. Keeps for a week. Good with soup. Try it."
    for values in ({"title": "Our cakes", "text": text}, {"title": "Our bread", "text": text}):
        assert call(admin, "POST", "/ideas/saved", values)["status"] == 201

    # 1. Each topic has five titles. Two are selected for one, none for the other.
    open_from_menu(admin, "Create post")
    topics = admin.get_by_role("list", name="My topics")
    bread = topics.get_by_role("listitem", name="Our bread")
    expect(bread.get_by_role("checkbox")).to_have_count(5)
    cakes = topics.get_by_role("listitem", name="Our cakes")
    expect(cakes.get_by_role("checkbox")).to_have_count(5)
    write = admin.get_by_role("button", name=re.compile("^Write \\d+ selected"))
    expect(write).to_be_disabled()
    bread.get_by_role("checkbox", name="Dark and soft").check()
    bread.get_by_role("checkbox", name="Good with soup").check()
    expect(bread).to_contain_text("2 selected")
    expect(cakes).to_contain_text("No post")
    expect(write).to_have_text("Write 2 selected posts")
    write.click()

    # 2. The posts are selected already, and one of them is taken out again.
    posts = admin.get_by_role("list", name="Ready posts").locator("> li")
    expect(posts).to_have_count(2)
    plan = admin.get_by_role("button", name=re.compile("^Schedule"))
    expect(plan).to_have_text("Schedule 2 selected posts")
    expect(posts.nth(0)).to_contain_text("Dark and soft")
    expect(posts.nth(0)).to_contain_text("Baked at seven.")
    posts.nth(1).get_by_role("button", name="Reject").click()
    expect(plan).to_have_text("Schedule 1 selected post")
    plan.click()
    expect(admin.get_by_text("1 post is scheduled")).to_be_visible()
    [made] = json.loads(call(admin, "GET", "/posts?group=upcoming")["text"])
    assert made["topic_title"] == "Dark and soft"

    # 3. The other topic is still there, and a new one gets titles as well.
    expect(topics.get_by_role("listitem", name="Our bread")).to_have_count(0)
    expect(cakes.get_by_role("checkbox")).to_have_count(5)
    admin.get_by_label("Add a topic").fill("Diwali offers")
    admin.get_by_role("button", name="Add", exact=True).click()
    diwali = topics.get_by_role("listitem", name="Diwali offers")
    expect(diwali.get_by_role("checkbox", name="Diwali offers")).to_be_visible()
    admin.set_viewport_size({"width": 360, "height": 740})
    assert admin.evaluate("document.documentElement.scrollWidth <= innerWidth")
    cakes.get_by_role("button", name="Remove topic").click()
    cakes.get_by_role("button", name="Yes").click()
    expect(cakes).to_have_count(0)
    admin.get_by_role("link", name="Write a post yourself").click()
    expect(admin.get_by_label("Text", exact=True)).to_be_visible()


def test_posting_on_facebook_by_hand(new_page, test_engine, site_storage, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", site_storage)
    admin = new_page()
    # Nothing of the test reaches the real website.
    admin.context.route("https://www.facebook.com/**", lambda r: r.fulfill(body="Facebook"))
    admin.context.grant_permissions(["clipboard-read", "clipboard-write"])
    register(admin, "Hand Bakery", "admin@hand.example")
    path = "/accounts/facebook/connect"
    assert call(admin, "POST", path, {"name": "Hand Page"})["status"] == 200
    admin.goto("/create")
    admin.get_by_label("Text", exact=True).fill("Fresh bread today")
    admin.get_by_role("radio", name="On a day").check()
    admin.get_by_role("button", name="Schedule").click()
    mine = admin.get_by_role("list", name="Your posts")
    mine.get_by_role("button", name="Post on Facebook myself").click()
    with admin.context.expect_page() as opened:
        mine.get_by_role("link", name="Copy text and open Facebook").click()
    expect(opened.value).to_have_url("https://www.facebook.com/")
    opened.value.close()
    expect(mine.get_by_text("The text is copied.")).to_be_visible()
    assert admin.evaluate("navigator.clipboard.readText()") == "Fresh bread today"
    admin.set_viewport_size({"width": 360, "height": 740})
    assert admin.evaluate("document.documentElement.scrollWidth <= innerWidth")
    mine.get_by_role("button", name="I have posted it on Facebook").click()
    mine.get_by_role("button", name="Yes").click()
    expect(mine.get_by_text("Posted by you")).to_be_visible()
    admin.goto("/publishing")
    expect(admin.get_by_text("A person posted it themselves")).to_be_visible()
    expect(admin.get_by_role("button", name="Post on Facebook myself")).to_have_count(0)
    admin.get_by_role("button", name="It is not on Facebook yet").click()
    expect(admin.get_by_text("It was not posted yet.")).to_be_visible()
    expect(admin.get_by_role("button", name="Post on Facebook myself")).to_be_visible()


def test_every_page_fits_on_a_phone(new_page, work):
    page = new_page()
    page.set_viewport_size({"width": 360, "height": 740})

    def fits():
        return page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    for path in ("/login", "/register", "/forgot-password", "/status"):
        page.goto(path)
        expect(page.get_by_role("heading", level=1)).to_be_visible()
        assert fits(), path
    register(page, "Phone Company With A Rather Long Name", "phone@example.com")
    assert fits()

    # The menu is behind a button, and closes after choosing a page.
    link = page.get_by_role("navigation").get_by_role("link", name="Documents")
    expect(link).to_be_hidden()
    page.get_by_role("button", name="Menu").click()
    open_more(page)
    link.click()
    expect(page.get_by_role("heading", name="Documents")).to_be_visible()
    expect(link).to_be_hidden()
    file = {"name": "a_long_name" * 8 + ".txt", "mimeType": "", "buffer": b"Text"}
    page.get_by_label("Add documents").set_input_files(file)
    expect(page.get_by_text("Waiting to be read")).to_be_visible()
    assert fits()

    fill_in_profile(page)
    competitor = {"name": "A_long_name" * 15, "website": "delta.example"}
    added = json.loads(call(page, "POST", "/competitors", competitor)["text"])
    research = f"/research/competitors/{added['id']}"
    for path, body in (
        ("/research/market", {"period": "month"}),
        ("/research/suggestions", None),
        (research, None),
    ):
        assert call(page, "POST", path, body)["status"] == 202
    work()
    strategy = json.loads(call(page, "POST", "/strategies", {"months": 3})["text"])
    work()
    approve_strategy(page, work)
    month = next_month_of(page)
    body = {"month": month, "per_week": 5}
    assert call(page, "POST", "/topics/plans", body)["status"] == 202
    long = {"title": "A_long_name" * 15, "text": "T", "reasoning": "R"}
    long |= {"planned_on": month, "kind": "event"}
    topic = approve_topic(page, **long)
    chosen = {"version": topic["version"] + 1, "platforms": ["x", "youtube"]}
    contents = f"/topics/{topic['id']}/contents"
    made = json.loads(call(page, "POST", contents, chosen)["text"])
    work()
    body = {"version": 3, "caption": "long_word" * 50, "hashtags": ["a" * 90]}
    assert call(page, "PUT", f"/contents/{made[0]['id']}", body)["status"] == 200
    account = {"name": "A_long_name" * 15}
    path = "/accounts/linkedin/connect"
    assert call(page, "POST", path, account)["status"] == 200
    planned = approve_topic(page, **long)
    content = approve_content(page, work, planned, ["linkedin"])["linkedin"]
    body = {"version": content["version"], "at": f"{month}T10:00"}
    path = f"/contents/{content['id']}/post"
    assert call(page, "POST", path, body)["status"] == 201

    add_numbers(page, {"name": "a_long_name" * 12 + ".csv", "mimeType": ""})
    assert fits()
    for path in (
        "/week",
        "/business",
        "/business?period=week",
        "/ideas",
        f"/ideas?day={month}",
        f"/create?day={month}",
        f"/topics?day={month}",
        f"/topics?view=week&day={month}",
        f"/topics/{topic['id']}",
        f"/content/{topic['id']}",
        f"/content?day={month}",
        f"/content/{planned['id']}",
        f"/calendar?day={month}",
        f"/calendar?view=week&day={month}",
        "/publishing",
        "/accounts",
        "/analytics",
        "/",
        "/strategies",
        f"/strategies/{strategy['id']}",
        "/market",
        "/competitors",
        f"/competitors/{added['id']}",
        "/profile",
        "/brand",
        "/search",
        "/team",
        "/audit-log",
        "/settings",
        "/account",
    ):
        page.goto(path)
        expect(page.get_by_role("heading", level=1)).to_be_visible()
        page.wait_for_load_state("networkidle")
        assert fits(), path
