# MarketMind: status and local guide

Last updated: 2027-01-01. Asked for in Part 11 and section 13 of the master plan. Technical details are in `CLAUDE.md`.

## Status of the 16 modules

- **Works**: built and tested with real data.
- **Works with samples**: the whole workflow is built and tested, but the AI's texts are samples.
- **Mock**: the whole workflow is built and tested, but nothing leaves this PC.

| Module | Status | Still to come |
|---|---|---|
| 1 Onboarding and business profile | Works | |
| 2 Knowledge base | Works | XLS and DOC files (decision of the user) |
| 3 Market intelligence | Works with samples | Real AI and sources; search trends if a source is allowed |
| 4 Competitor intelligence | Works with samples | Real AI. Competitor websites are really read |
| 5 AI marketing strategy | Works with samples | Real AI |
| 6 Topic planner | Works with samples. Topics from your documents, products and competitors' websites, and My topics, are real | Real AI; searching the internet for a subject |
| 7 Topic approval | Works | |
| 8 Platform selection | Works | |
| 9 Social account management | Mock | Real sign-in at each platform |
| 10 AI content studio | Works with samples | Real AI. Pictures and videos are uploaded by people |
| 11 Content approval | Works | |
| 12 Social media calendar | Works | |
| 13 Publishing manager | Mock, with Create post as the short way | Real posting, Facebook and Instagram first |
| 14 Analytics | The chart of post status works. There are no performance numbers yet | Reading numbers from real platforms |
| 15 Main dashboard | Works | |
| 16 Settings and administration | Works | |

## Start MarketMind on this PC

MySQL (the Windows service `MySQL81`) must be running. Then open three terminals in the project folder:

```powershell
# 1. Backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
# 2. Worker: reads documents, does the AI work and publishes
.\venv\Scripts\python.exe backend\worker.py
```

```powershell
# 3. Pages
cd frontend
npm.cmd run dev
```

Open http://localhost:5173 in the browser. http://localhost:5173/status shows whether the backend and MySQL are connected.
Stop each program with Ctrl+C.

After a new version of the program, first bring the database up to date:

```powershell
.\venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

## Settings

The file `.env` in the project folder has the settings. It is never saved in Git. `.env.example` explains each one.

| Setting | Now | Meaning |
|---|---|---|
| `AI_MODE` | `mock` | Samples, no cost. `gemini` is the real AI on a free plan: needs the two keys below |
| `GEMINI_API_KEY` | Empty | Free key from https://aistudio.google.com/apikey. Only for test data: Google may use and read it |
| `TAVILY_API_KEY` | Empty | Free key from https://app.tavily.com, for internet search in research |
| `SOCIAL_MODE_DEFAULT` | `mock` | Nothing is posted |
| `APP_ENV` | `development` | Anything else needs HTTPS |

## Try the short way

1. Register a company. Home shows the first steps.
2. Add products in the business profile, or upload a document, so that topics appear.
3. Under Accounts, connect a mock account for Facebook.
4. Under Find topics, press Create post at a topic, or search for a subject first. Save for later collects topics in My topics.
   With a website in the business profile, press Get topics from my website: its pages and headings become topics.
5. The title, text and hashtags are filled in, from your own information and without AI. Read and change them, add a picture,
   choose Facebook, and check the suggested day and time.
6. Open Calendar and choose the day, to move, cancel or publish the post. The worker must be running.
7. See the chart and the list of posts in Analytics.

## Try the whole workflow with the AI's plan

These pages are behind "More" in the menu.

1. Register a company. Fill in the business profile until "More about your company" on Home no longer says "Needed before the AI can start".
2. Upload a document, wait for "Ready", and find a fact with Search.
3. Start a market research. Ask for competitors, confirm one, and research it.
4. Create a strategy, read it, send it to review and approve it.
5. Let the AI plan topics for next month, and approve some.
   Open a day in Monthly plan to approve or reject what is planned for it, or to find ideas for it.
6. Open an approved topic under Content, choose platforms, and approve the content.
7. Connect mock accounts for these platforms.
8. Publish one now, and schedule another one. See both in Calendar and Publishing.
9. See Home and Analytics. Invite somebody as Viewer, and check that they can only read.

## Tests

`CLAUDE.md` says how to run them. They cover sign-in, roles, company isolation, every module, the approvals, scheduling, publishing,
errors, and starting again after a crash. The page tests use the real pages in Microsoft Edge.

## Known limitations

- Everything that the AI writes is a sample, and all posts are mocks. Samples are not based on the content of your documents.
- A ready post on Create post is put together from sentences of your own information, without AI. Its text is as good as that information, and in the same language.
- Posts go out only while the PC, MySQL and the worker are running. A post that is more than 10 minutes late is not sent; a person decides.
- Ideas come from at most 10 pages of each competitor's website, read when their research starts. Their social media is not read.
- There is no email service. Invitations and password links are copied and sent by hand.
- One login belongs to one company.
- Scanned PDFs, files with a password, and websites built only by JavaScript cannot be read.
- Some limits of LinkedIn and Facebook are not confirmed: see `PLATFORM_CAPABILITIES.md`.
- It was tested on one PC with small amounts of data, not with many people at once.
- Going live needs the steps under "Before going live" in `CLAUDE.md`.

## Decisions that the user must make

| Decision | Why it matters |
|---|---|
| API key and budget for the real AI | Stage 12 cannot start without it |
| Facebook Page, Instagram professional account and Meta developer account | First real platforms |
| Hosting for pictures | Instagram only takes them from a public web address |
| Packages for old XLS and DOC files | They are not installed |
| Final product name | "MarketMind" is a working name |
