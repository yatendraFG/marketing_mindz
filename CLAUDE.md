# MarketMind: project context

Keep this file up to date: revise it at the end of every stage and whenever a decision changes.
Never put passwords, API keys or other secrets in it.

Last updated: 2027-01-02 (the free demo is online at https://marketmind-demo-mz8t.onrender.com: `docs/RENDER_DEMO.md`)

## Product

AI-powered business intelligence, marketing strategy and social media management platform.
Multi-tenant SaaS for small and medium businesses. "MarketMind" is a working name; the final name is undecided.

The user's aim (2027-01-01): an easy tool for beginners to plan, post and schedule on social media, with analytics. Everyday work must
stay simple. The flow they asked for: topics from the own knowledge base -> search for topics -> collect them in one place -> give each
a day and time -> connect accounts -> posts go out by the calendar -> chart of the status of posts -> analytics reports.

Core rule: recommendations must be based on the individual company's knowledge, never generic.

Workflow: company profile and documents -> knowledge base -> market and competitor research -> strategy ->
**strategy approval** -> topic calendar -> **topic approval** -> platform selection -> content generation -> **content approval** ->
publish or schedule -> analytics -> dashboard.

## The newest plan

`docs/MASTER_PROMPT_V2.md` came from the user on 2027-01-01, word for word; do not edit it. `docs/GAP_REPORT.md` compares it with the project.
The user wants the flow completed by it, tested with free APIs first and paid ones later. It asks for approval of decisions about
architecture, security, database structure and scope. The user approved on 2027-01-01: keep the project, follow the order in
`docs/GAP_REPORT.md`, and send research questions and data of test companies to Google Gemini and Tavily (free plans).

## The user's master plan

`docs/MASTER_INSTRUCTIONS.md` is the user's complete plan, saved word for word on 2026-12-31. Do not edit it. Read the section
about a module before planning its stage, and use its report format (section 12) at the start and end of every stage.
Its section 14 ("start with Part 1 only") is history: the PRD, the technology and Stages 0 to 3 were approved before.

The user agreed on 2026-12-31 to follow it in these five points, where the earlier plan was different:

| Topic | What to build | When |
|---|---|---|
| Market research | Weekly, monthly and quarterly research | Done in step 4D |
| Competitor findings | Also services, launches, business news and market moves | Done in step 4D |
| Business profile | Also a business category and marketing goals | Done in step 4F |
| Strategy approval | A manager approves the strategy before topics are made | Done in Stage 5 |
| File types | Also JSON and MD | Done in step 4F |
| Old Office files | XLS and DOC need new packages (`python-calamine` for XLS, `sharepoint-to-text` for DOC); not installed | User decides |
| Search trends | Only if there is a reliable and allowed source; check and report it | Stage 12 |

Each stage still builds its backend and pages together, instead of the whole backend first.

## Working rules from the user

- Work stage by stage and follow the plan. Since 2027-01-01 the user does not want to be asked for permission at every step:
  go on by yourself, and report the decisions you made. Still ask before spending money, installing packages, deleting
  something, pushing to GitHub, or using real accounts and keys.
- Do not add, remove or skip features without approval. Ask when a requirement is unclear.
- Do not delete existing files or folders without approval, and do not overwrite existing configuration.
- Local Windows PC only: no cloud deployment and no paid services without approval. On 2027-01-01 the user approved one exception: a free demo on Render, only with mocks.
- Always show clearly what is mock and what is real. Never invent analytics.
- Secrets live only in `.env` (ignored by Git).
- The user writes in Hinglish; replies in Hinglish are fine. The pages are in English only. Posts are in the language of the business profile.

## Technology

| Area | Choice |
|---|---|
| Frontend | React + Vite, JavaScript |
| Backend | FastAPI, SQLAlchemy, Alembic, Python 3.11 |
| Database | MySQL Server 8.0.46 locally; upgrade to 8.4 LTS before going live |
| AI | LangChain and LangGraph behind a replaceable provider layer |
| Models | Samples, or Google Gemini `gemini-3.8-flash` on its free plan for tests; later `claude-sonnet-5-6` (main) and `claude-haiku-5-5` (simple tasks) |
| Internet search | Tavily, 1,000 free searches a month |
| Knowledge search | Local embeddings (`BAAI/bge-small-en-v1.5`) stored in MySQL, compared in Python |
| Background jobs | APScheduler in a separate worker, with jobs saved in MySQL |
| Real posting | Our own app at Meta for Facebook, and Buffer's web API (free plan: 3 accounts) for Facebook and Instagram |
| Testing | pytest; Playwright for key screens |

LangChain and LangGraph are installed for Stage 4. Loading both takes about 60 MB, so only the separate research program does it.
LangSmith tracing stays off: `ai.py` switches it off for every program that uses the AI.

The PC has 8 GB RAM and no dedicated graphics card: keep things light, with no Docker or local AI models.

## Decisions

- One login belongs to one company for now, but the design must allow agencies with several companies later.
- MySQL has no row-level security, so the backend must filter every private query by company, with tests that prove it.
- Super Admin has no default access to private company data.
- Three mandatory approvals for what the AI plans: strategy, topic and content (strategy added by the user on 2026-12-31).
- On "Create post" there is only one: the person's press on "Post now" or "Schedule" (approved by the user on 2027-01-01).
- Approval state lives in MySQL, not in LangGraph. The AI can never approve or publish.
- Self-approval is allowed. Editing approved content requires a new approval.
- Rejected items are closed. Revision requests go back for editing and review.
- Missing information: ask for critical items; otherwise continue and list the gaps.
- Uploads: PDF, DOCX, TXT, XLSX, CSV, PPTX, JSON, MD. Scanned PDFs (OCR) are out of scope.
- Research and plans run on request. The weekly calendar is a detailed view of the monthly plan.
- The AI writes image and video prompts only; users upload the media themselves.
- Social accounts can be connected at any time, through official OAuth only. No scraping.
- Platforms: LinkedIn, Instagram, Facebook, X, YouTube, Pinterest. All start in mock mode.
  YouTube is the first real test. X stays mock because posting costs money.
- Missed scheduled posts are flagged for a decision, never sent late automatically.
- AI spending is $0 during development; about $10 is available after it for real AI testing.

## Roles

| Role | Access |
|---|---|
| Super Admin | Manages companies on the platform; no private company data |
| Company Admin | Everything within their own company |
| Marketing Manager | All company work except company settings, team, permissions and connecting social accounts |
| Social Media Manager | Topics, content, approvals, media, social accounts and publishing; views research and strategies |
| Viewer | Read-only |

## Modules

1 Onboarding and business profile, 2 Knowledge base, 3 Market intelligence, 4 Competitor intelligence,
5 AI marketing strategy, 6 Topic planner, 7 Topic approval, 8 Platform selection, 9 Social account management,
10 AI content studio, 11 Content approval, 12 Calendar, 13 Publishing manager, 14 Analytics, 15 Main dashboard,
16 Settings and administration.

## Stages

| Stage | Builds | Modules | Status |
|---|---|---|---|
| 0 | Setup: backend, frontend, MySQL connected | None | Done |
| 1 | Registration, login, five roles, company isolation, audit log | 1, 16 (part) | Done |
| 2 | Business profile and brand guidelines | 1, 16 (part) | Done |
| 3 | Document upload, website reading, knowledge search | 2 | Done |
| Design | Side menu, icons, colours and mobile view for all pages; no new features | None | Done |
| 4 | Market and competitor research (mock) | 3, 4 | Done |
| 5 | Marketing strategy | 5 | Done |
| 6 | Topic planner and topic approval | 6, 7 | Done |
| 7 | Platform selection, content studio, media upload | 8, 10 | Done |
| 8 | Content approval | 11 | Done |
| 9 | Social accounts, calendar, publishing (mock) | 9, 12, 13 | Done |
| 10 | Analytics and main dashboard | 14, 15 | Done |
| 11 | Remaining settings, full security and workflow testing | 16 | Done |
| Ideas | Topics from competitors' pages, research a subject, choosing for each day | 4, 6, 7 | Done |
| Plan V2, 1 and 2 | Free real AI with a check of its statements; audience, objective, platform, type, time, priority, top five, language | 3, 4, 5, 6, 10 | Done |
| Plan V2, 3 | Business reports: numbers from CSV and XLSX, charts, a report of the AI, Word and Excel downloads | 14, 15 | Done |
| Simple | Six everyday pages, My topics, Create post, chart of post status | 6, 12 to 15 | Done |
| Plan V2, 4 | Facebook and Instagram through Buffer, and their numbers | 9, 13, 14 | Done for Facebook; Instagram is still to be tried |
| My week | Ready posts for a week, also several about the same topic; the selected ones are scheduled together | 6, 10 to 13 | Done |
| Own accounts | Each company signs in to its own Buffer account | 9, 13 | Built; to be tried with the real Buffer |
| Own Meta app | "Connect Facebook" without Buffer, for every company | 9, 13, 14 | Built; to be tried with the real Facebook |
| 12 | Paid AI, an own Meta app, then YouTube | 3, 4, 5, 6, 10, 13, 14 | Not started |

## Current state

- `backend/app`: `main.py` (`GET /health`, API under `/api`), `config.py` (reads the root `.env`), `database.py` (MySQL connection).
- `backend/tests`: health tests. One of them needs the local MySQL service to be running.
- `frontend/src/App.jsx`: all page addresses, and who may open them. Hiding a page is only for convenience; the backend checks access.
- `frontend/src/api.js`: every backend call goes through `api`. `hooks.js`: `useAccount`, `useLoad` (read) and `useAction` (change).
  `ui.jsx`: shared fields, messages and buttons; use `SaveForm` for forms that save. `labels.js`: every name for a role, field or
  audit log action. Add a label there for each new action. `usePolling` loads a page's data again while the worker is busy.
  Pages of the knowledge base: `/documents` (files and website), `/documents/<id>` (its text, section by section) and `/search`. `SaveForm` also makes `Layout.jsx` warn before unsaved text is lost. `pages/`: one file per page. `/status` shows whether the backend and MySQL are connected.
- Design ("B: Lively", chosen by the user on 2026-12-31): plum side menu, marigold highlights, violet buttons, fonts Figtree and
  Bricolage Grotesque, icons from `lucide-react`; all free and served by the app itself. Every colour is a variable at the top of
  `index.css`, for light and dark mode. Use the existing classes and `ui.jsx` (`Badge`, `ConfirmButton`, `Page`) for new pages.
  Add new pages to `mainPages` (every day) or `morePages` (behind "More") in `Layout.jsx`. Every page must fit on a phone (360 pixels); a test checks it.
- `backend/tests/test_browser.py`: page tests and the workflows of all stages, with `test_the_whole_workflow` from registration to dashboard. Uses the real pages in Microsoft Edge, with its own servers on ports 8001 and 5174 and the
  test database. Never run pytest twice at the same time on the same database (see "Tests" below).
  Never stop a run halfway (no `timeout`): it can leave the test tables half changed.
  When the PC sleeps during a run, the browser test of that moment fails; run it again.
- `backend/app/models.py`: account, session, invitation, password reset, login attempt and audit log tables.
- `backend/app/auth.py`: `POST /api/auth/register`, `login`, `logout` and `GET /api/auth/me`. Use `CurrentAccount` to get the signed-in user.
- `backend/app/permissions.py`: the one list of what each role may do. Protect every API with `Depends(require(Permission.X))`.
- `backend/app/tenancy.py`: company isolation. Every table with a `company_id` must use `CompanyOwned`. The API session then
  filters it automatically, refuses raw SQL, and stops when no company is known. Only code that finds out which company
  a user belongs to may use `ALL_COMPANIES`.
- Company knowledge tables in `models.py`: `business_profiles`, `products`, `audiences`, `objectives`, `marketing_goals`, `brand_guidelines`.
  They use `Versioned`, which raises `StaleDataError` when two people change the same row. `main.py` turns that into a 409.
- `backend/app/profile.py`: `/api/profile`, `/api/profile/products` (also `audiences`, `objectives`, `marketing_goals`) and `/api/brand`. Changes must
  send the `version` that the user was looking at (0 when nothing is saved yet). `missing_info()` says what is not filled in:
  AI work must stop while `required` is not empty, and list `recommended` as gaps.
- `backend/app/documents.py`: `/api/documents`. The file is the body of the request, not a form, so that it is read only after the
  login and role were checked. `storage.py`: limits, content checks, and the files in `storage/<company>/<random name>`
  (ignored by Git; `STORAGE_DIR` in `.env` can move it). Tables: `documents` and `document_sections`.
- `backend/app/website.py`: reads up to 20 pages of one website, as a separate program like `extraction.py` (stops after 150
  seconds and keeps what it has). Every connection must go through `_connect()`, which refuses addresses on this PC or a
  private network. Follows `robots.txt`, redirects only within the site, and leaves out menus and most footers.
- `POST /api/knowledge/website` (in `knowledge.py`): asks the worker to read the website of the business profile, or read it again.
  A website is a row in `documents` with kind `website`, a `url` and no file; each company has one. On reading again,
  switched-off sections with the same text stay off, and old text stays if the website has a problem (status `ready` with an `error`).
- `backend/worker.py`: the background program. Every 5 seconds it reads the documents that are waiting, then does the research
  and then writes the strategies, topics and content that are waiting. A MySQL lock allows only one worker at a time, and work left behind by a crash is done again.
- `backend/app/extraction.py`: turns one file into sections of at most 1,000 characters with their source. It runs as a separate
  program for each file (limit 120 seconds) and must not import other parts of the app.
- `backend/app/embeddings.py`: the search model, in `models/` (65 MB, ignored by Git, downloaded at first use). The backend loads
  it at the first search and then uses about 260 MB instead of 65 MB. The worker uses a separate program that ends afterwards.
  After changing `EMBEDDING_MODEL`, every document must be read again.
- `backend/app/knowledge.py`: `search()` finds the best sections of one company, with source and score. Results below
  `MIN_SCORE` (0.45, tried out with 20 questions) are left out. The AI stages must get document facts through this function.
- `backend/app/gemini.py` (through `ai.py` only) and `web_search.py` (through `research_flow.py` only) are plain web calls, without new packages.
  With `AI_MODE=gemini`, research first searches the internet (5 searches for the market, 3 for a competitor, 2 for suggestions). A finding counts
  only with the address of a page that we gave to the AI, and its date comes from the search. Suggested competitors must be named on a page.
  A search never has documents, goals or the company's name. Google may use and read what the free plan gets: test data only.
  When the chosen Gemini model is busy or at its limit (about 5 questions a minute), `OTHER_MODELS` take over. Long list limits make Gemini
  refuse a schema, so `simple_schema()` tells them in words.
  Tests never ask the real services: `conftest.py` forces the mock, and `test_gemini.py` gives the answers itself.
- `backend/app/claims.py`: `check()` asks the AI a second question: what do these texts say about the company that its own facts do not say?
  An instruction alone (`NO_CLAIMS`) was not enough. Topics with such a statement are left out, and the AI is told when it tries again. Content is
  written once more; what is left is in `contents.error`, starting with `claims.NOTE`, and the API gives it as a warning until a person
  changes the text. A ready post gets a note. Findings never count as facts about the company; what a person wrote does. Strategies are not checked.
  Tasks with `is_simple` ask `gemini.QUICK_MODEL` first, which takes 2 to 3 seconds: this check, and ready posts.
  The AI must name the closest fact for each statement; without that it reported true sentences in Hindi.
- `backend/app/suggested.py`: audience, objective, platform, post type and priority, shared by strategy items and topics (`Suggested` in
  `models.py`, `SuggestedData` in `schemas.py`, `Suggested.jsx`). All may be empty. Items also have a `period` and a `top_rank`: `with_top()` always
  gives the best five a number. Topics also have a `planned_time`, which a ready post and "Schedule" start with. The suggested
  platform is ticked when content is made. A time is a guess of the AI, because there are no numbers of real posts yet.
- `business_profiles.platforms` (the AI suggests only these) and `language`. Only tasks with `is_public` (content and ready posts) use the language;
  strategies, topics and prompts stay in English. The list of languages is in `schemas.py` and in `labels.js`. Without AI, a ready post
  keeps the language of the company's own text.
- `backend/app/ai.py`: the only place that talks to an AI, through `ask(task, facts)`. `AI_MODE=mock` gives samples; `anthropic` is
  refused until Stage 12. `research_tasks.py`: the questions, the shape of the answers, and the samples (no numbers, links or names).
- `backend/app/business.py`: `/api/business`, the company's own numbers. A table comes twice: `/preview`, and `/imports` with `ImportChoices` as JSON
  in the address. The file is deleted before anything is saved. Tables: `business_metrics`, `business_imports`, `business_points` (one row for each
  day, group and number) and `business_reports`. For the same number, a newer table replaces everything between its first and last day.
  Points are saved with `bulk_insert_mappings`, which goes around `tenancy.py`, so the company is filled in there.
- `backend/app/tables.py`: reads a CSV or XLSX file as a separate program like `extraction.py`. Rows without a day, days in the future and cells that
  are not a number are left out and counted. When 3/4 can be April or March, a person is asked.
- `backend/app/business_numbers.py`: the arithmetic, without AI. Only complete periods are compared, missing ones are not 0, and `notes` say in words
  what cannot be said. `for_ai()` gives the numbers to reports and strategies, never to topics or posts: sales figures are not for customers.
- `backend/app/business_flow.py` and `business_tasks.py`: the AI's report, as a separate program like `strategy_flow.py`. An insight is left out without a
  fitting source (`NEEDED`), or when it has a number that is not in the facts; whole numbers up to 10 are allowed. It cannot see a right number
  with a wrong meaning. `business_files.py`: the Word and Excel files; text in Excel is never a formula.
- `frontend/src/pages/Business.jsx` (`/business`, behind "More") and `AddNumbers.jsx`: the numbers with charts, adding a table, and reports.
- `backend/app/competitors.py`: `/api/competitors`, at most 10 per company. Tables for research: `competitors`, `research_runs`
  and `research_findings`; `is_sample` on a run says that nothing in it is real.
- `backend/app/research.py`: `/api/research/market` (start, and list of all runs), `/api/research/runs/<id>` (with findings) and
  `/api/research/findings/<id>` (switch on or off). One market research at a time per company; asking again returns the busy one.
  `/api/research/competitors/<id>` works the same for each confirmed competitor, and `/api/research/suggestions` asks for competitors.
- Suggestions become `competitors` with `is_confirmed` false. `POST /api/competitors/<id>/confirm` agrees; removing one refuses it.
  A sample competitor cannot be edited, so that a real company never carries the label "Sample".
- Competitor websites: the worker reads at most 10 pages before each research, into `competitor_sections`, never `document_sections`.
  `GET /api/competitors/<id>/website` shows the text. A website that fails does not stop the research; `error` then says so.
- Market research has a `period` (week, month or quarter). While one period is busy, another one is refused.
- `frontend/src/Research.jsx`: start, progress, findings and history, shared by `/market` and `/competitors/<id>`. `/competitors` has the
  list and the suggestions. Show everything that is not real with `<Badge kind="sample">`.
- `frontend/src/Strategy.jsx`: status, text and editor of a strategy, for `/strategies` (start, the one in use, and all) and
  `/strategies/<id>` (text, next step, editing and history). `Badge kind="neutral"` is for a status that is neither good nor bad.
- `frontend/src/pages/Topics.jsx` (`/topics`: ask the AI, month or week calendar, add a topic, approve several) and `TopicPage.jsx`
  (`/topics/<id>`: decide, edit, history). The address keeps the view and the day. `Topic.jsx`: status and form of a topic.
  `Review.jsx`: the history that strategies and topics share. `dates.js`: all work with days; days are text such as `2027-01-31`.
- `frontend/src/pages/Contents.jsx` (`/content`: the approved topics of a month, with the status of each platform) and
  `TopicContent.jsx` (`/content/<topic id>`: choose platforms, upload files, and the content of every platform). `Content.jsx`: the
  box of one platform (text, problems, files, edit, write again, take away, older texts). `Upload.jsx`: the upload box that
  documents and media share. `canEditContent` in `hooks.js` says who may work with content.
- `backend/app/research_flow.py`: the LangGraph workflow collect -> ask -> check -> save, as a separate program for each research
  (limit 300 seconds; review it for the real AI; up to 300 MB while it runs). Real findings without a source are left out. A bad answer is asked for once more.
- `backend/app/strategies.py`: the rules for approving a strategy. Every decision goes through `decide()`, every edit
  through `open_for_editing()`, and Stage 6 must get its strategy from `approved_strategy()`. What the worker runs must never
  import this file; a test checks it, so new programs for the worker must be added to that test.
  Tables: `strategies`, `strategy_items` and `strategy_reviews` (who decided what about which version; rows are only added).
- `backend/app/strategies_api.py`: `/api/strategies` (start with `months`, and list), `/<id>` (read with items and reviews; `PUT`
  saves the whole text), `/<id>/submit`, `/<id>/decision` (approved, rejected, revision_requested) and `/<id>/new-version`
  (the AI writes it again from the request for changes). Every change sends the `version` that was on the screen.
  Editing an approved strategy answers with the copy, so the ID changes. Evidence is never taken from the request; an item
  that a person added has none. Only one strategy at a time is written. While the AI writes a new version, the old one cannot
  be changed; when it is ready, the old one becomes `replaced`, and when it fails, the old one stays open.
- `backend/app/strategy_flow.py`: writes one strategy as a draft, as a separate program like `research_flow.py` (limit 300 seconds).
  `strategy_tasks.py`: the question, the shape of the answer and the sample. Every fact has an ID; the AI must name the IDs that
  an item is based on. Unknown IDs are left out, then items without evidence, and all six sections must remain.
  It uses the newest finished market research of each period, and the newest research of each confirmed competitor.
  With `based_on_id`, the AI also gets the old strategy and the last request for changes.
  Stage 12: check how long the facts can get, because every finding is sent in full.
- `backend/app/topics.py`: the rules for approving topics. Every decision goes through `decide()` (one or several
  topics: all or none), every edit through `open_for_editing()`, and Stage 7 must get its topics from `approved_topics()`.
  What the worker runs must never import this file. Tables: `topic_plans` (one request to the AI, for one month), `topics`
  (each with its day and the strategy it was made from) and `topic_reviews`.
- `backend/app/topics_api.py`: `/api/topics` (`start` and `end`, at most 62 days; `POST` adds one by a person), `/planning` (today, the
  months that can be planned, the approved strategy), `/plans` (ask the AI for a month, and list), `/decision` (one topic, or
  several to approve together), `/<id>` and `/<id>/rewrite`. The weekly calendar is the same list with other dates.
  A plan only fills up a month: topics that are not rejected count, so asking twice does not double them.
- `backend/app/quick_posts.py`: "Create post". `POST /api/quick-posts` makes an approved topic without a strategy, approved content for each
  platform, and their posts: all or nothing. It uses `add_approved()` in `topics.py` and `contents.py`, and `add_post()` in `publishing.py`, so
  the limits, accounts and the worker are the same. `/check` gives the previews and saves nothing. The source is a topic of the monthly plan
  (`topic`) or one of My topics (`saved_idea_id`). `POST /api/media` uploads a file before its post exists; unused ones are removed after a day.
- `GET /api/ideas/website` (`website_ideas()` in `ideas.py`): every page of the company's own website and the headings on it as topics, with the
  state of the reading. Find topics has the button that asks the worker to read it. `/api/ideas/knowledge` leaves the website out.
- `backend/app/drafts.py`: `POST /api/quick-posts/draft` makes a ready post (title, text, hashtags, shorter texts where needed, next free day)
  from a topic, without saving. The real AI writes it when there is one; otherwise, or when it fails, it is put together without AI.
  `version` 1, 2, ... are other versions.
- "My topics" is the table `saved_ideas`, with `/api/ideas/saved` in `ideas.py`. A used one gets its `topic_id` and leaves the list.
  `/api/ideas/knowledge` shows products and parts of documents as ideas, without AI.
- `frontend/src/pages/CreatePost.jsx` (`/create`, with `?idea=`, `?topic=` and `?day=`). `Day.jsx`: everything of one day, shared by `/calendar`
  and `/topics` (named "Monthly plan"). `/ideas` is named "Find topics"; with `?day=` it adds topics to the monthly plan instead.
- `frontend/src/pages/MyWeek.jsx` (`/week`): asks `GET /api/ideas/week` (`suggest_week()` in `ideas.py`) for free days and topics (or the person chooses them: `?idea=`), then
  `/quick-posts/draft` for each one in turn, and sends each post that was selected to `POST /api/quick-posts`. So there is no new table, and the
  rules are those of Create post. What is not scheduled is lost when the page closes; its topics stay in My topics.
  `PostFiles.jsx` and `postDraft.js` have what it shares with Create post.
- `frontend/src/PostMaker.jsx`: writes, shows and schedules ready posts. My week and Create post share it, each with its own first view (`Start`).
  `PostTitles.jsx` is the one of Create post. `POST /api/quick-posts/titles` (`titles()` in `drafts.py`) gives the titles and saves nothing; the page
  keeps them until it is loaded again. The five newest topics get them by themselves, others with a button, because the free AI is limited.
  Without the AI, titles are the company's own sentences. `/create?own=1` opens the editor for one post.
- `backend/app/ideas.py`: `/api/ideas/competitors` (pages of confirmed, real competitors as ideas) and `/api/ideas/search` (what documents
  and competitors say about a subject). No AI. `POST /api/topics` takes `competitor_url` or `document_section_id`; `evidence_of()` looks it
  up and saves it. Evidence of a competitor's page has a `url`. `knowledge.search_competitors()` searches their pages, apart from `search()`.
  The worker fills `competitor_sections.embedding` last (`prepare_competitor_search`). For competitors it reads articles and other pages in turn.
- `backend/app/topic_flow.py`: writes the topics of a month (`plan`), or one topic again after a request for changes (`topic`), as
  a separate program like `strategy_flow.py`. `topic_tasks.py`: the questions and samples. `planning.py`: which days can be
  planned, with today in the company's time zone. An incomplete week gets fewer topics. The AI chooses the days; topics
  on other days, without real evidence, or repeated are left out. When some are missing after the second try, the plan is `ready`
  with a note in `error`. When writing one topic again fails, it goes back to `revision_requested` with the reason.
- `backend/app/platforms.py`: what each platform accepts, with the source of each number. `text_problems()` and `media_problems()`
  say in words why something cannot be posted. The limit is for the text with call to action and hashtags together.
- Approving content is in `backend/app/contents.py` too: `submit()` sends a draft to review, and only without `problems`. Every
  decision goes through `decide()` (one or several: all or none; it needs the version of the content and of its topic).
  Another text or other files make it a draft again. Publishing must get its content from `approved_contents()` in `approved.py`: an
  approval counts for one version of the topic only. API: `POST /api/contents/<id>/submit` and `/api/contents/decision` (one, or several to
  approve together). `ToReview` in `Review.jsx` is the list that topics and content share. Table `content_reviews`: who decided what about which version; rows are only added.
- `backend/app/contents.py`: the rules for making content. `choose_platforms()` only adds platforms without content yet, edits go
  through `open_for_editing()`, and `ask_ai_to_write_again()` first saves the old text with the comment in `content_rewrites`.
  What the worker runs must never import this file. Tables: `contents` (one for each topic and platform), `content_rewrites`,
  `media` (files of a topic) and `content_media` (which of them a platform uses). When `contents.topic_version` is not the
  version of the topic, the content comes from an older topic; the worker sets it after writing.
- `backend/app/content_flow.py`: writes the content of one topic for one platform as a draft, as a separate program like
  `strategy_flow.py`. `content_tasks.py`: one question for each platform, with only the parts that it uses. When a text is over a
  limit or has a banned word, the AI is asked once more and told why; after that the draft is saved with its problems.
  When writing again fails, the old text stays with the reason in `error`. Only without any text is it `failed`.
- `backend/app/contents_api.py`: `/api/platforms` (what each one uses and accepts), `/api/topics/<id>/contents` (read, and choose
  platforms), `/api/contents` (`start` and `end`, like topics), `/api/contents/<id>` (read with older texts, `PUT` the whole text,
  `DELETE` with `version` takes the platform away), `/<id>/media` (which files it uses) and `/<id>/rewrite`. `problems` say why it
  cannot be posted (over a limit, missing or wrong files); `warnings` are banned words of the brand guidelines.
- `backend/app/media.py`: `/api/topics/<id>/media` (upload and list) and `/api/media/<id>/file`. A file that a platform uses cannot be
  removed, so content never changes unnoticed. `uploads.py`: receiving a file, shared with `documents.py`.
- `backend/app/publishing.py`: what people decide about posts: `schedule()` (now or later), `reschedule()` and `cancel()`. Tables:
  `social_accounts` (one for each platform) and `posts`. A content has one active post at most (`is_active`, checked by MySQL), and cannot
  change while it has one. Lock order everywhere: topic, content, post. What the worker runs must never import this file.
- `backend/app/publisher.py`: posts what is due, every 5 seconds in the worker, beside the other work and with its own MySQL lock.
  It checks approval, account and files once more. The state `publishing` is saved before the platform is asked, so a crash never causes a
  second post: `is_uncertain` then asks a person to look. Only `social.NotPosted` with `temporary` is tried again.
- `backend/app/social.py`: the only place that talks to platforms. `SOCIAL_MODE_DEFAULT=mock` posts nothing; with `buffer`, Facebook and Instagram
  are real and the others stay mocks; `real` is only our own app at Meta, and refused without it. A mock account or post never becomes real by changing the mode.
- `backend/app/buffer.py`: Buffer's web API, only used by `social.py`. Every function gets an `Access` from `buffer_login.py`: for the company
  `BUFFER_COMPANY_ID` the key `BUFFER_API_KEY`, for every other company its own sign-in. `BufferProblem` means that certainly nothing was posted; `Unclear` that nobody knows. Buffer has
  no protection against sending twice, so after `Unclear` a person must look. Tests answer for Buffer: nothing is sent.
- `backend/app/buffer_login.py`: each company's sign-in at Buffer (OAuth with PKCE). Table `buffer_connections`, tokens encrypted with
  `TOKEN_ENCRYPTION_KEY`. A refresh token works once, and using an old one ends the sign-in: so renew only in `access()`, which locks the row.
  The API is in `accounts.py` (`/api/accounts/buffer`, `/sign-in`, `/callback`, `/sign-out`), the page in `BufferSignIn.jsx`.
  `backend/https_callback.py` is only for the PC, because Buffer returns to https only. Setup: `docs/BUFFER_SIGN_IN.md`.
- `backend/app/meta.py`: Facebook Pages through Meta's Graph API, without Buffer. Its IDs begin with `meta:` in `channel_id` and `external_id`.
  `provider.py` has what it shares with `buffer.py`; `vault.py` encrypts tokens and proves who started a sign-in; `connections.py` decides which
  of the two a company can reach. `SignInEnded` in an answer makes the page ask to connect again. Setup and limits: `docs/META_APP.md`.
- `backend/app/meta_login.py` and `meta_api.py` (`/api/accounts/meta`, `/sign-in`, `/callback`, `/sign-out`): table `meta_connections`, with the
  token of the person (only for the list of Pages) and of the chosen Page (for posting). Lock order: this row, then the account. Page: `FacebookSignIn.jsx`.
- A real post stays `publishing` with an `external_id` until `_follow_up()` in `publisher.py` hears from Buffer that it is sent or refused.
  `posts.channel_id` keeps the account that the person saw: when another one is connected later, the post is not sent there.
- `backend/app/post_numbers.py`: fills `post_metrics` twice a day for 31 days. Buffer itself asks the platforms once a day, and says 0
  when a platform gave no number for something.
- `backend/app/accounts.py`: `/api/accounts` (all platforms), `/<platform>/connect` and `/disconnect`. `posts_api.py`: `/api/posts` with
  `group` (attention, upcoming, history), `/api/contents/<id>/post`, `/api/posts/<id>` (`PUT` moves it), `/<id>/cancel`, and
  `/api/calendar`. Times in requests and answers are in the company's time zone; MySQL has UTC.
- `frontend/src/Post.jsx`: state and buttons of a post, shared by `/publishing` and `/content/<topic id>`. `PlatformMark.jsx`: the coloured letters of a platform, which
  are not its logo. `Calendar.jsx`: month and week,
  shared by `/topics` and `/calendar` (`usePeriod` in `hooks.js` keeps the view in the address). `/accounts`: social accounts.
- `backend/app/analytics.py`: `/api/analytics` (`days`: 30, 90 or 365), with `statuses` (posts in each state, real and mock apart) and `OFFERED`: which numbers each platform gives for a post.
  Table `post_metrics` has the newest number of each kind for real posts.
- `backend/app/dashboard.py`: `/api/dashboard`, the overview on Home (`frontend/src/Dashboard.jsx`). `to_decide` has only what this role
  may decide about; add a name and page for each new kind to `TO_DECIDE` in `labels.js`.
- `backend/tests/test_security.py`: goes through every API: roles, other websites and safe headers. A new API that changes something
  must be added to its lists; the test says so.
- `docs/PROJECT_STATUS.md`: status of the modules, how to start, checklist, limitations and open decisions. Keep it up to date.
- `docs/PLATFORM_CAPABILITIES.md`: what each platform allows, costs and asks for, with sources. Read it before Stage 12.
- `backend/app/company_settings.py`: `/api/company`, the company name and time zone, and `/connections`: what is mock and what is real.
- `frontend/src/theme.js`: light, dark or the same as the device, saved in the browser. Colours use `light-dark()` in `index.css`.
- `backend/app/passwords.py`: changing your own password, and single-use reset links valid 24 hours. `team.py` creates
  them for team members, `backend/manage.py` for Company Admins.
- `backend/app/team.py`: members, roles and invitations. `invitations.py`: accepting an invitation. A removed member's
  account stays, and they return with their old password. An email can be in only one company.
- `backend/app/companies.py`: Super Admin lists, suspends and reopens companies.
- `backend/app/mailer.py`: emails through Brevo's web API, because Render's free plan blocks mail servers. Needs `BREVO_API_KEY` and `MAIL_FROM`
  (a sender confirmed at Brevo); these two also count in the demo. `POST /api/auth/forgot-password` emails a link for one hour, and its answer never
  tells whether the account exists. At most one in 5 minutes and 5 a day for a person, 100 a day for all. Without the two settings,
  `/forgot-password` says whom to ask. A link must never be shown to the person who asked for it. Tests answer for Brevo: nothing is sent.
- Links that the React app handles: `/reset-password#token=...` and `/accept-invitation#token=...`.
- `backend/app/audit_api.py`: `GET /api/audit-log`, for Company Admins only.
- `backend/app/audit.py`: call `record()` in the same transaction as the change it describes.
- Changes sent by other websites are refused (`Origin` check in `main.py`). Error messages never repeat what was typed.
- `backend/migrations`: Alembic database changes. Change `models.py` and add a migration together; a test fails if they differ.
- `database/setup.sql`: creates `marketmind` (real data) and `marketmind_test` (wiped by every test run).
- MySQL runs as the Windows service `MySQL81` on port 3306. `MySQL80` points to the same server and data
  folder, so never run both; it is set to manual start.

## Run it locally (PowerShell, from the project root)

```powershell
# Backend: http://127.0.0.1:8000/health
.\venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# Frontend, in a second terminal: http://localhost:5173
cd frontend
npm.cmd run dev

# Worker, in a third terminal: reads documents, does the AI work and publishes
.\venv\Scripts\python.exe backend\worker.py

# Apply database changes
.\venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head

# Create the Super Admin (asks for a name and password)
.\venv\Scripts\python.exe backend\manage.py create-super-admin you@example.com

# Reset link for a Company Admin who forgot their password
.\venv\Scripts\python.exe backend\manage.py reset-link someone@example.com

# Tests and checks
.\venv\Scripts\python.exe -m pytest backend
cd frontend; npm.cmd run lint
```

Tests: the whole suite takes about 14 minutes. In Git Bash its two halves can run at the same time, each with its own database:

```bash
./venv/Scripts/python.exe -m pytest backend/tests/test_browser.py -q &
TEST_DATABASE=marketmind_test_2 ./venv/Scripts/python.exe -m pytest backend -q --ignore=backend/tests/test_browser.py &
wait
```

## Stage 1 rules (approved and built)

1A tables, 1B registration/login/logout/audit log, 1C roles and company isolation, 1D team/invites/Super Admin,
1E React pages, 1F full workflow test.

- Team members join by a single-use invite link (48 hours) that the admin copies. Links for a forgotten password go by email since
  2027-01-02, when Brevo is set up. Before going live, invitations will also be sent by email (user's decision, 2026-12-31).
- Company Admins create reset links for their team. A Company Admin's own reset is a command on this PC;
  Super Admin cannot reset it, because that would open private data.
- Login uses a secure server-side session cookie, valid 7 days. Passwords: 10+ characters, Argon2.
  Five wrong passwords cause a 15-minute wait.
- Company identity always comes from the login, never from the request.
- The last Company Admin cannot be removed or downgraded.
- Only the Company Admin sees the audit log, for their own company. Super Admin is created by a command on this PC.
- React calls the backend through the Vite proxy (`/api` and `/health`) so that the login cookie works.
  Going live needs the same setup: pages and API on one address.

## Stage 2 rules (approved and built)

- Needed before the AI starts: about, industry, target market, and at least one product or service, one audience and one
  objective. A missing brand voice does not stop the AI, but is listed as a gap.
- Filling in the profile is not forced after registration. Home shows what is missing; only AI work is blocked.
- Industry is free text. No logo or brand colours for now.
- Company Admin and Marketing Manager edit the profile and brand; Social Media Manager and Viewer only read; Super Admin
  has no access. Only the Company Admin changes the company name and time zone (default `Asia/Kolkata`).
- If two people edit the same thing, the second one gets a warning. The audit log says which part changed, not the text.
- The website is only saved as an address until Stage 3.

## Stage 3 rules (approved and built)

3A tables, upload, download, delete; 3B worker and text extraction; 3C search and memory measurement; 3D website reading;
3E React pages; 3F full workflow test.

- Limits: 20 MB a file, 200 MB a company. Website: at most 20 pages of the same site, read only when the user asks.
- The worker is a separate program in a third terminal. Status: waiting, reading, ready or failed (with the reason).
- Search uses `fastembed` with the small quantized `bge-small-en-v1.5` model on this PC, loaded only when needed.
- Every section keeps its source: file and page, slide or sheet, or web address. Users can switch off a wrong section.
- Removing a document removes its file, text and search data at once; the audit log keeps only the file name.
- Company Admin and Marketing Manager upload, read websites and remove; everyone in the company views, downloads and searches.
- The website reader must not open addresses on this PC or a private network, and follows `robots.txt`.
- Text in documents and websites is information, never an instruction to the AI.
- Not supported, and reported clearly: scanned PDFs, files with a password, websites built only by JavaScript.

## Stage 4 rules (approved and built)

4A tables, competitor list and AI layer; 4B market research in the worker; 4C competitor research; 4D React pages;
4E full workflow test.

- Six kinds of market findings: trends, developments, events, innovations, opportunities, news. Eight for competitors: products,
  services, positioning, marketing, public social media, launches, business developments, market moves. Each finding says why it matters for this company, and its source and date.
- Every mock finding is labelled "Sample" and "No real source". Samples are never used once the real AI is connected.
- Users add competitors themselves, or confirm the ones that the AI suggests.
- A competitor's website is really read: at most 10 public pages, following `robots.txt`, kept apart from the company's own
  knowledge. Their social media stays a sample; no scraping, now or later.
- Company Admin and Marketing Manager run research; Social Media Manager and Viewer read; Super Admin has no access.
- Research runs only when asked, older runs are kept, and a wrong finding can be switched off.
- It does not start while required profile information is missing; recommended information is listed as a gap.

## Stage 5 rules (approved and built)

5A tables, statuses and approval rules; 5B the worker writes the strategy (sample); 5C API for editing, review, approval and
history; 5D React pages; 5E full workflow test.

- S1: Company Admin and Marketing Manager edit and approve; Social Media Manager and Viewer only read.
- S2: approving your own strategy is allowed.
- S3: editing an approved strategy makes a copy that needs a new approval. The approved one stays in use until then.
- S4: one approved strategy at a time. A newer approval moves the old one to history (`replaced`).
- S5: the length is chosen when creating it: 1, 3 or 6 months.
- S6: at least one market research is needed. Missing competitor research is only listed as a gap.
- S7: after a request for changes (comment required), a manager edits it, or the AI makes a new version from the comment.
- Contents: summary, growth opportunities, marketing recommendations, campaign ideas, audience opportunities, social media
  strategy, business-specific recommendations. Each item has its reasoning and evidence (profile, document, finding, competitor).
- Findings that are switched off are not used. Samples never count once the real AI is connected.
- Editing a strategy that is in review makes it a draft again. Rejected and replaced ones are closed.

## Stage 6 rules (approved and built)

6A tables and approval rules; 6B the worker writes the topics (sample); 6C API; 6D pages with monthly and weekly calendar;
6E full workflow test.

- T1: Company Admin, Marketing Manager and Social Media Manager edit and approve topics; Viewer only reads.
- T2: 2, 3 or 5 topics a week, chosen when starting.
- T3: for the current or the next month. In the current month, only days after today.
- T4: decide about one topic, or approve several together.
- T5: editing an approved topic needs a new approval.
- T6: after a request for changes (comment required), a person edits it, or the AI writes only that topic again.
- T7: when a newer strategy is approved, older topics stay and show that they come from an older strategy.
- T8: people can add topics themselves; these need approval too.
- New and changed topics are in review at once; there is no separate draft. Rejected topics are closed.
- Topics need an approved strategy. Six kinds: business, event, trend, product or service, educational, promotional.

## Stage 7 rules (approved and built)

7A tables, platform rules, permissions; 7B the worker writes the content (sample); 7C API for platforms, editing and media;
7D pages; 7E full workflow test.

- P1: Company Admin, Marketing Manager and Social Media Manager work with content; Viewer only reads.
- P2: 1 to 6 platforms for each approved topic, with separate content for each platform.
- P3: caption, title, description, hashtags, call to action, image prompt and video prompt; only those that a platform uses.
- P4: content that is over a limit is saved as a draft with a clear warning, but cannot go to review in Stage 8.
- P5: the AI can write one platform again after a comment; the old text stays in the history.
- P6: media are JPG, PNG and MP4: 10 MB a picture, 100 MB a video, 1 GB a company.
- P7: when a topic changes later, its content stays and shows that it comes from an older topic.
- P8: a platform can be taken away after a confirmation, with its text and history, but not while the AI is writing. The files of
  the topic stay (approved on 2027-01-01).

## Stage 8 rules (approved and built)

8A tables, statuses and approval rules; 8B API; 8C pages; 8D full workflow test.

- C1: Company Admin, Marketing Manager and Social Media Manager review; Viewer only reads.
- C2: what the AI wrote stays a draft until a person sends it to review.
- C3: content with a problem (over a limit, missing or wrong files) cannot go to review. A banned word is only a warning.
- C4: changing the text or files of content in review or approved makes it a draft, which needs a new approval.
- C5: a request for changes needs a comment. Then a person edits it, or the AI writes it again from that comment.
- C6: rejected content is closed. Once somebody decided about content, its platform cannot be taken away any more, so that
  the history stays (this limits P8 of Stage 7).
- C7: when the topic changes, the approval does not count for publishing. First the topic is approved again, then the content.
  Its text may go to review again without a change.
- C8: decide about one, or approve several together.

## Stage 9 rules (built)

The user asked on 2027-01-01 to go on without approval of every step, so these were decided while building and reported.

- A1: one account for each platform. Company Admin and Social Media Manager connect accounts; the Marketing Manager only sees them.
- A2: only mock accounts for now. Every account and post shows "Mock", and a published mock says that nothing was really posted.
- A3: Company Admin, Marketing Manager and Social Media Manager schedule, publish and cancel; Viewer only reads.
- A4: only approved content can be scheduled, at most one year ahead. Content with a post is closed until the post is cancelled.
- A5: a post that is more than 10 minutes late is never sent, but "Missed"; a person decides (another time, now, or cancel).
- A6: content is posted once. After that it is closed.
- A7: after a certain and temporary failure the worker tries up to 3 times. When nobody knows whether it was posted, a person must look.
- A8: a disconnected account, or an approval that ended (such as a changed topic), makes the post fail with the reason.
- A9: suspended companies post nothing.
- The calendar shows posts on their own day, and everything else on the day of its topic, with filters for platform and status.

## Stage 10 rules (built)

- D1: no number is ever made up. Mock posts have no performance numbers, also not samples, and the page says why.
- D2: "No data" (not reported), "Not offered" (the platform does not give it) and 0 are three different things.
- D3: numbers are totals of the posts published in the last 30, 90 or 365 days. The page says how many of them have numbers.
- D4: everyone in the company sees the dashboard and analytics. "Waiting for you" shows only what the role may decide about.
- D5: real and mock posts are always counted apart.

## Stage 11 rules (built)

- E1: everyone can change their own name. The email stays, because it is the login.
- E2: the only preference is the appearance (device, light or dark), saved in the browser.
- E3: Company settings shows whether the AI and social media are mock or real. It is chosen in `.env`, not on a page.
- E4: the Team page shows what each role may do. The roles are fixed; there are no roles of your own.
- E5: every answer of the API has safe headers, and the list of all APIs (`/docs`) exists only in development.

## Topic ideas rules (built)

Asked for by the user on 2027-01-01: choose for each day what to post, from topics of the AI, of competitors and of the manager.

- F1: ideas come from the websites of competitors, never from scraping their social media. Only the idea is used, never their text
  (see G8). The topic names the page that it came from.
- F2: researching a subject searches the own documents and the competitors' pages, for $0. The internet follows with the real AI.
- F3: several topics can be planned for one day. People approve one and reject others; nothing is rejected by itself.
- F4: everyone sees the ideas; Company Admin, Marketing Manager and Social Media Manager make topics from them.
- Facebook and Instagram are the most important platforms for the user. Meta's pages suggest that accounts of people with a role on our app
  work without App Review, but do not say it; check it with a test Page. Instagram pictures need a public web address.

## Simple design rules (built)

Asked for by the user on 2027-01-01. They approved G1 and G2, and gave the flow under "Product".

- G1: the menu has Home, Find topics, Create post, Calendar, Analytics and Accounts. Everything else is behind "More"; nothing was removed.
- G12: My week is the seventh everyday page (the user chose it on 2027-01-01). 3, 5 or 7 posts about different topics, on free days
  spread over the next seven. Each post must be selected, a change takes that away, and one button schedules only the selected ones.
  That press is the approval.
- G13: the person can also choose the topics, with 1, 2, 3 or 5 different posts about each, at most 14 at once (asked for by the user on
  2027-01-01). Without the AI there are only as many as the own text and up to
  five sections of the documents have parts (`is_repeat` in `drafts.py`), and the page says so. The topic
  stays in My topics until its last post on the page is scheduled (`keep_idea` in `quick_posts.py`).
- G14: Create post first shows five titles for each of My topics (asked for by the user on 2027-01-01). Only posts with a ticked title
  are written. They come back already selected, unless something must be looked at: a doubtful statement, a missing picture, or the AI
  that stopped. The press on "Schedule" stays the approval. Topics of the monthly plan are not in this view, because one of them gives one post.
- G2: a post made on "Create post" needs no strategy or separate approval. Pressing the button is the approval, saved with the name.
  What the AI plans for a month keeps all three approvals. The AI never posts by itself.
- G3: topics from documents and products are their real text, without AI and for $0. The real AI can write better ones later.
- G8: choosing a topic opens a ready post. Its sentences are only the company's own, except for the closing line. A competitor's words are
  never used, and then the person writes the title. Notes on the page say where the text comes from and what is missing.
- G9: the title is the first line of a post, except on YouTube and Pinterest. Hashtags go below every text, also a platform's own text.
- G10: a ready post suggests the next day without a post, at 10:00. The person chooses the platforms, and presses the button.
- G11: each product gives several topics: an introduction, one for each of the first two audiences, and questions.
- G4: one text goes to all chosen platforms, and each one can get its own text. Problems are shown before posting.
- G5: the same text for the same platform within 10 minutes is refused, so that a double click posts once.
- G6: the chart counts posts by state. Performance numbers still come only from real platforms.
- G7: Company Admin, Marketing Manager and Social Media Manager create posts; Viewer only looks.

## Business report rules (built)

Step 3 of `docs/GAP_REPORT.md`, built on 2027-01-01 and reported to the user.

- H1: the numbers and charts are calculated by the code. The AI only writes the text of a report, and samples are labelled.
- H2: with too little history the page says so. Nothing is guessed: a trend needs three complete periods, and a comparison two.
- H3: a change from 10% counts as important. It is shown as good or bad only as the person chose: more, less or neither is better.
- H4: tables are CSV or XLSX, with a date in each row: 5 MB, 50,000 rows, 20 numbers and 100,000 saved values a company.
- H5: Company Admin and Marketing Manager add numbers and ask for reports; everyone in the company sees and downloads them.
- H6: removing a table removes its numbers. Older numbers that it replaced do not come back.
- H7: with the free AI, the page warns that only test numbers may be used, because reports and strategies send them to Google.

## Real posting rules (built)

Step 4 of `docs/GAP_REPORT.md`. The user approved Buffer on 2027-01-01, with an own Meta app later.

- I1: a person signs in to Facebook and Instagram on buffer.com, and chooses the Page or account under Accounts. No passwords in MarketMind.
- I2: one key in `.env` serves one company. Every other company signs in to its own Buffer account (approved by the user on 2027-01-02; an own
  Meta app later). Not tried with the real Buffer yet: it needs an App Client that the user registers.
- I10: every company can connect its own Facebook Page directly (approved by the user on 2027-01-02). Until Meta has reviewed the app, only its
  testers can connect, and only they see the posts; the page says so until `META_APP_IS_LIVE=true`. Instagram is not built for this way.
- I9: Company Admin and Social Media Manager sign in and out. Signing out disconnects the real accounts. No likes and views this way.
- I3: our worker sends a post at its time. It is not planned at Buffer, so changing, cancelling and the approvals keep working here.
- I4: samples are never posted for real. Personal Instagram accounts and Facebook groups cannot be used, and the page says why.
- I5: ask the user before the first real post.
- I6: "Post on Facebook myself" (also Instagram; approved by the user on 2027-01-01) is for people without a connected account. It copies the
  text and opens the website; the person posts there and says that the post is there, which can be taken back. We believe them: `is_by_hand` on a post, which then counts as
  real, without numbers. It is not offered while a real post still goes out by itself, and never for samples. `ByHand.jsx`, `by_hand()` in `publishing.py`.
- I8: a real account can take the place of a mock with one button. Posts that were planned for the mock are then refused, never sent.
- I7: no browser automation and no stored logins of Facebook or Instagram, also not through an MCP server.

## Demo rules (online since 2027-01-02)

- J1: the demo on Render is free, public and only mock. `DEMO=true` ignores every key of the AI, search and Buffer, also by mistake (`config.py`).
  Only emails with password links may be real.
- J2: `backend/server.py` runs the backend and the worker in one program, only there: 512 MB of memory. On the PC they stay separate.
- J3: its database is TiDB Cloud, because there is no lasting free MySQL. `DB_KIND=tidb` turns on TLS and `backend/app/tidb.py`, which changes
  three things in our SQL. New SQL must not need `SKIP LOCKED`, CHECK rules or other things that TiDB lacks. The PC stays on MySQL.
- J4: `SERVE_PAGES=true` lets `backend/app/pages.py` send the built pages from the address of the API, with a `Content-Security-Policy`.
- J6: new code reaches the demo only after a push and "Deploy latest commit" on Render. The values of its database are in `.env.demo` (ignored by Git).
- J5: `VITE_DEMO=true` at the build shows `DemoNotice` on every page.

## Before going live

- The local `.env` uses the MySQL `root` account by the user's choice. Switch to a limited account
  (`marketmind_user` already exists) and set strong passwords.
- Upgrade MySQL to 8.4 LTS.
- Send invitations by email (password links already can: `mailer.py`), from an own domain.
- Review the login wait: anyone who knows an email can cause the 15-minute wait for it.
- Set `APP_ENV` to something else than `development`: the login cookie then needs HTTPS, and `/docs` is off.
- The server that sends the pages must add a `Content-Security-Policy` and `X-Frame-Options`; the backend only does it for the API.
- `TOKEN_ENCRYPTION_KEY` must not change once social accounts are connected, or they must be reconnected.
