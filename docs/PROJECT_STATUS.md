# MarketMind: status and local guide

Last updated: 2027-01-01. Asked for in Part 11 and section 13 of the master plan. Technical details are in `CLAUDE.md`.

## Status of the 16 modules

- **Works**: built and tested with real data.
- **Works with the free AI**: tried out with Google Gemini and a made-up company. With `AI_MODE=mock` the texts are samples.
- **Mock**: the whole workflow is built and tested, but nothing leaves this PC.

| Module | Status | Still to come |
|---|---|---|
| 1 Onboarding and business profile | Works, with wanted platforms and the language of posts | |
| 2 Knowledge base | Works | XLS and DOC files (decision of the user) |
| 3 Market intelligence | Works with the free AI, for test data, with real links | Search trends if a source is allowed |
| 4 Competitor intelligence | Built for the free AI. Competitor websites are really read | Trying it out with a real competitor |
| 5 AI marketing strategy | Works with the free AI, for test data | Paid AI for private data |
| 6 Topic planner | Works with the free AI, for test data. Topics from your documents, products and competitors' websites, and My topics, are real | Searching the internet for a subject |
| 7 Topic approval | Works | |
| 8 Platform selection | Works | |
| 9 Social account management | Facebook and Instagram through Buffer work; a first real post went to a Facebook Page. Instagram is not tried yet. The others are mocks | A real Instagram account |
| 10 AI content studio | Works with the free AI, for test data | Pictures and videos are uploaded by people |
| 11 Content approval | Works | |
| 12 Social media calendar | Works | |
| 13 Publishing manager | Works with mocks, with Create post as the short way. Facebook and Instagram through Buffer are built | The first real post |
| 14 Analytics | The chart of post status works. Reading numbers of real posts is built, not yet tried | Numbers of a real post |
| 14 Business reports | Works: numbers from CSV and XLSX, charts, Word and Excel downloads. The text of a report uses the free AI, for test data | Numbers of social media |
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
| `AI_MODE` | `gemini` | The real AI on a free plan, with the two keys below. `mock` gives samples |
| `GEMINI_API_KEY` | Set | Free key from https://aistudio.google.com/apikey. Only for test data: Google may use and read it |
| `TAVILY_API_KEY` | Set | Free key from https://app.tavily.com, for internet search in research |
| `SOCIAL_MODE_DEFAULT` | `mock` | Nothing is posted. `buffer`: Facebook and Instagram are real |
| `BUFFER_API_KEY` | Empty | Key of a free account on buffer.com, with all permissions |
| `BUFFER_COMPANY_ID` | Empty | The one company that may use this Buffer account. The Accounts page tells the number |
| `META_APP_ID`, `META_APP_SECRET`, `META_REDIRECT_URL`, `META_CONFIG_ID` | Empty | So that every company can connect Facebook without Buffer: `docs/META_APP.md` |
| `META_APP_IS_LIVE` | `false` | `true` only after Meta has reviewed the app |
| `BUFFER_CLIENT_ID`, `BUFFER_CLIENT_SECRET`, `BUFFER_REDIRECT_URL` | Empty | So that every other company can sign in to its own Buffer account: `docs/BUFFER_SIGN_IN.md` |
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

## Try five titles for each topic

1. Save some topics on Find topics, and open Create post. Each topic shows five titles. Without the AI there can be fewer.
2. Tick the posts that you want, choose the platforms, and press Write selected posts. Titles without a tick are not written or posted.
3. Read the posts. Reject or change some, and press Schedule.

## Post on Facebook or Instagram yourself

Works without a real connected account. Schedule a post, and press "Post on Facebook myself" beside it on Create post, Calendar or Publishing.
The text is copied and Facebook opens in your browser. Paste it, post it, come back, and press "I have posted it on Facebook".

## Try a whole week at once

1. Connect an account under Accounts, and have some products, documents or your website, so that there are topics.
2. Open My week, choose 3, 5 or 7 posts and the platforms, and press Prepare. With the free AI, this can take a few minutes.
3. Read each post. Select it, change it, ask for another version or topic, or reject it. Instagram needs a picture first.
4. Press Schedule. Only the selected posts go into the calendar.

For several posts about one topic, press "Several posts" beside it on Find topics, or choose "Topics that I choose" on My week. Then say
how many posts you want about each topic. Without the AI there may be fewer, because only your own sentences are used.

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

## Try a business report

1. Open More, Business reports. Choose a CSV or XLSX file: the first row has the names of the columns, and every other row has a date.
   For example `Date,Product,Sales` and below it `2026-11-01,Bread,1200`.
2. Check what each column means, and press Add these numbers. See the charts for weeks, months and quarters.
3. Press Write a monthly report. The worker must be running. Download the report as Word, and the numbers as Excel.

## Connect a real Facebook Page or Instagram account

Tried with a real Facebook Page (text only). Instagram and pictures are not tried for real yet. Instagram must be a business or creator account; that is free in the Instagram app.

1. Make a free account on buffer.com, and connect the Page or Instagram account there.
2. Create a key with all permissions on https://publish.buffer.com/settings/api. Put it in `.env` behind `BUFFER_API_KEY=`, never in a chat.
3. Set `SOCIAL_MODE_DEFAULT=buffer` in `.env`, and start the backend and the worker again.
4. Open Accounts, disconnect the mock account, and press Connect. The page tells the number for `BUFFER_COMPANY_ID`. Enter it, and start both again.
5. Choose the Page or account. From now on, posts on it are public.

## Show a demo on the internet

The free demo, with samples only: https://marketmind-demo-mz8t.onrender.com. `docs/RENDER_DEMO.md` explains it.

## Tests

`CLAUDE.md` says how to run them. They cover sign-in, roles, company isolation, every module, the approvals, scheduling, publishing,
errors, and starting again after a crash. The page tests use the real pages in Microsoft Edge.

## Known limitations

- Posts are mocks until Buffer is connected. Real posting was only tested with made-up answers of Buffer.
- Buffer checks the size and shape of a picture or the length of a video only when the post goes out, so a post can still be refused then.
- "Connect Facebook" was only tested with made-up answers. Before Meta's review, only testers can use it and see its posts.
- The sign-in of each company at Buffer was only tested with made-up answers. Companies that use it get no likes and views.
- Numbers of real posts come once a day, and for 30 days. Buffer says 0 when a platform gives no number.
- The real AI is a free plan for test data: it is sometimes busy, has limits, and can make mistakes, so read everything.
- The suggested time of a topic is a guess of the AI, not measured. It can only be measured with real posts.
- On the free plan, content for one platform took up to two minutes when Google was busy.
- A second question to the AI compares topics and posts with your own information. In tests it found the made-up claims, but it can miss one. Strategies are not compared.
- A business report is checked for numbers that the AI made up, but not for a right number in a wrong sentence. The charts are calculated by the code.
- Numbers need a table with a date in each row. Tables with a column for every month cannot be read.
- With the free AI, reports and strategies send the business numbers to Google: use test numbers only.
- Research depends on what the search finds. The links are real pages, but a summary can still be wrong: open the link before using a fact.
- A ready post on Create post is put together from sentences of your own information, without AI. Its text is as good as that information, and in the same language.
- Posts go out only while the PC, MySQL and the worker are running. A post that is more than 10 minutes late is not sent; a person decides.
- Posts on My week that are not scheduled yet are lost when the page is closed. A rejected topic can be suggested again another time.
- Ideas come from at most 10 pages of each competitor's website, read when their research starts. Their social media is not read.
- "Forgot password" sends a link by email only after `BREVO_API_KEY` and `MAIL_FROM` are filled in. Until then, and for invitations, links are copied and sent by hand.
- One login belongs to one company.
- Scanned PDFs, files with a password, and websites built only by JavaScript cannot be read.
- Some limits of LinkedIn and Facebook are not confirmed: see `PLATFORM_CAPABILITIES.md`.
- It was tested on one PC with small amounts of data, not with many people at once.
- Going live needs the steps under "Before going live" in `CLAUDE.md`.

## Decisions that the user must make

| Decision | Why it matters |
|---|---|
| Paid AI, such as Claude | Needed before private data of real companies is used |
| Facebook Page, Instagram professional account and Meta developer account | First real platforms |
| Hosting for pictures | Instagram only takes them from a public web address |
| Packages for old XLS and DOC files | They are not installed |
| Final product name | "MarketMind" is a working name |
