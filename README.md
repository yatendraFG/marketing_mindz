# MarketMind

A web application that helps small businesses plan, approve and schedule social media posts, based on their own company information.

**Live demo:** https://marketmind-demo-mz8t.onrender.com

The demo runs on a free server, so the first page can take a minute or more. It uses sample AI answers, publishes nothing, and can be emptied at any time.
To try it, create an account with test details, fill in the Business profile, and open **Create post**.

## What it does

1. **Knowledge:** a company fills in its profile, uploads documents (PDF, DOCX, PPTX, XLSX, CSV, TXT, JSON, MD) and lets the app read its website.
2. **Research:** reports about the market and competitors, with the source of each finding.
3. **Strategy and topics:** the AI proposes a strategy and a monthly topic plan. A person approves both.
4. **Content:** texts for LinkedIn, Instagram, Facebook, X, YouTube and Pinterest, checked against the limits of each platform, and approved by a person.
5. **Publishing:** a calendar, scheduled posts, and clear states such as published, failed or missed.
6. **Analytics:** the status of posts, and reports from the company's own sales tables.

For everyday use there is a short way: choose a topic, pick a title, and schedule the post.

## Technology

| Area | Used |
|---|---|
| Frontend | React, Vite, JavaScript |
| Backend | Python 3.11, FastAPI, SQLAlchemy, Alembic |
| Database | MySQL 8; TiDB Cloud for the demo |
| AI | LangGraph workflows, Google Gemini, Tavily search, and a sample mode without AI |
| Search by meaning | A small embedding model that runs locally (`bge-small-en-v1.5`) |
| Background work | A separate worker with APScheduler |
| Tests | pytest, and Playwright for the pages and whole workflows |

## Design decisions

- **Private data of each company:** MySQL has no row-level security, so the database session filters every query by company and refuses raw SQL. See [`tenancy.py`](backend/app/tenancy.py).
- **The AI cannot approve or publish:** approvals are rules in the backend and rows in the database. The programs that run the AI do not import the approval code, and a test checks this.
- **No double posts:** the state is saved before a platform is asked. When the result is unknown, a person must look. See [`publisher.py`](backend/app/publisher.py).
- **No invented numbers:** charts are calculated by code. "No data", "not offered" and 0 are shown as different things.
- **Sign-in:** server-side sessions in secure cookies, Argon2 passwords, five roles, and an audit log.

## What is real and what is a sample

| Part | State |
|---|---|
| Accounts, roles, documents, search, approvals, calendar | Work fully |
| AI | Samples by default; Google Gemini with your own free key |
| Posting | Mock by default; Facebook and Instagram through Buffer. A text post on a Facebook Page was tried for real, Instagram was not |
| LinkedIn, X, YouTube, Pinterest | Mock only |

## Run it locally

You need Python 3.11, Node.js 22.22 or newer, and MySQL 8. The commands are for Windows PowerShell, from the project folder.

```powershell
# 1. Packages
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend; npm.cmd ci; cd ..

# 2. Settings: fill in the MySQL user and password in .env
copy .env.example .env

# 3. Run database\setup.sql in MySQL, and then create the tables
.\venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

Then start three programs, each in its own terminal:

```powershell
# Backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# Worker: reads documents, does the AI work and publishes
.\venv\Scripts\python.exe backend\worker.py

# Pages: http://localhost:5173
cd frontend; npm.cmd run dev
```

No AI key is needed: the app starts with samples.

Tests use their own databases, which `setup.sql` creates. The page tests need Microsoft Edge:

```powershell
.\venv\Scripts\python.exe -m pytest backend
```

## Folders

| Folder | Contents |
|---|---|
| `backend/app` | API, rules, AI workflows |
| `backend/worker.py` | Background work |
| `backend/migrations` | Database changes |
| `backend/tests` | Tests |
| `frontend/src` | Pages |
| `docs` | Plans, status and the demo |

## Status

A working project in development, not a finished product. Known limits and open steps are in [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md).

It was built with the help of an AI coding assistant, Claude Code.
