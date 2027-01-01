# The new plan compared with the project

Made on 2027-01-01 from `MASTER_PROMPT_V2.md`. Nothing in the project was changed for it.

## What is there, and what is missing

| Phase of the new plan | In the project | Missing |
|---|---|---|
| 0 and 1 Foundation | Done | Nothing |
| 2 Accounts, roles, company isolation | Done, tested | Subscriptions of companies; a request limit beyond the one for logins |
| 3 Profile and knowledge base | Done, with sources and search | Preferred language, a list of wanted platforms, old DOC files, a separate vector database (MySQL does it now) |
| 4 Website analysis | Reads up to 20 pages, makes topics | Filling in products and audiences from the website |
| 5 Market and competitor research | Workflow, pages and sources; competitors' websites are really read | All findings are samples: no real AI, no internet search, no trends; no confidence shown |
| 6 Business intelligence | Nothing of its own | Import of business data, weekly to quarterly analysis, charts, risks, downloadable reports |
| 7 Strategy | Workflow with approval and evidence | Real AI; the top five with audience, platform, content type, period and priority |
| 8 Content ideas | Topics, approval, My topics, calendar | Real AI; audience, objective, post type, time and priority for each topic |
| 9 Content studio | All parts, editing, approval | Real AI |
| 10 Social accounts | Official-API design, scheduling, retries, all mock | Real Facebook and Instagram; several accounts for one platform |
| 11 Calendar and analytics | Month and week, history, status chart | Day view; real performance numbers |
| 12 AI agents | LangGraph workflows for research, strategy, topics and content | Business intelligence and content review |
| 13 Testing | Backend, isolation, security and page tests | Load tests |
| 14 Deployment preparation | List of steps | Docker files, monitoring, backup |

## Points in the new plan that need care

- It describes a large suite with 15 menu items. The wish from the same day was an easy tool for beginners with six pages. Both fit together when
  the everyday pages stay in front and the rest stays behind "More".
- It says "from scratch". Phases 0 to 4 exist and are tested, so starting again would only lose work.
- Google's official Trends API was opened as an alpha for a limited number of testers, so it cannot be planned on.
- "Top five" and "risks" need real research and business data first. Without them they would be made up.
- Docker is heavy for a PC with 8 GB memory. Its files can be written for going live, without using it every day.

## Free services for testing

| Need | Free choice | Limits |
|---|---|---|
| AI texts | Google Gemini API, `gemini-3.8-flash` | Google may use the texts, and people may read them: only test data. Numbers of requests are shown in the account and can change. Not allowed for users in the EEA, Switzerland and the United Kingdom |
| Internet search | Tavily, 1,000 credits a month, no card | A basic search is one credit. Gemini's own Google search is not in the free plan of this model |
| Knowledge search | On this PC, already working | None |
| Trends | None that is reliable | Search results can only show hints |
| Facebook and Instagram | Meta's official API | Needs a Page, a professional account and a developer account; Instagram needs pictures at a public address |

Sources: https://ai.google.dev/gemini-api/docs/pricing, https://ai.google.dev/gemini-api/terms, https://docs.tavily.com/guides/api-credits,
https://developers.google.com/search/apis/trends

## Proposed order

1. Real AI and internet search with the free services: research, strategy, topics and posts become real.
2. The missing fields of strategies and topics, the preferred language, and the top five.
3. Business intelligence: import of data, charts and downloadable reports.
4. Real Facebook, then Instagram, then their numbers in Analytics. Through Buffer, chosen on 2027-01-01; Meta's own app later.
5. Day view, DOC files, request limits, Docker files and the rest.
6. Paid AI, after the free test.
