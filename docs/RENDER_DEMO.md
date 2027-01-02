# Free demo on Render

Address: https://marketmind-demo-mz8t.onrender.com

A public demo for showing the app. Everything is mock: the AI gives samples, and nothing is posted.
Only emails with password links are real, when Brevo is set up.
The facts about the two services were read on their own pages on 2027-01-01.

| Part | Service | Free plan |
|---|---|---|
| Pages, backend and worker in one program | Render web service | 512 MB memory, 0.1 processor, sleeps after 15 minutes, 750 hours a month |
| Database | TiDB Cloud Starter (speaks MySQL) | 5 GB and 50 million request units a month, no credit card |

## Safety

- Never add a Gemini, Tavily or Buffer key. The demo also ignores them (`demo` in `backend/app/config.py`).
- Anyone who has the address can make an account. Show it only to people you choose, and use no real information.
- The three database values are typed in on Render. They never belong in GitHub or in a chat.
- It uses its own, new database. Nothing from the PC is copied.

## Steps

1. Make an account on https://tidbcloud.com and create a Starter instance, in Singapore if it is offered. Do not add a card or a spending limit.
2. Press Connect there and generate a password. Note the host, the user name (with its prefix, such as `abc123.root`) and the password.
3. Try it from the PC first. Make a file `.env.demo` in the project folder (Git ignores it) with these lines, filled in:

   ```
   DB_HOST=
   DB_USER=
   DB_PASSWORD=
   ```

4. Push the code to GitHub.
5. Sign in on https://render.com with GitHub. Choose New, Blueprint, this repository, and the branch `stage-1-accounts`.
6. Render reads `render.yaml` and asks for `DB_HOST`, `DB_USER` and `DB_PASSWORD`. Type them in, check that the plan is Free, and press Apply.
7. Wait for the build, and open the address that Render shows.

Optional, so that "Forgot password?" sends an email: make a free account on https://www.brevo.com, confirm a sender under Senders,
and create an API key. Type the key into `BREVO_API_KEY` and the sender's address into `MAIL_FROM`, on Render under Environment.
Without them the page only says whom to ask.

New code is not taken over by itself: press Manual Deploy on Render.
To end the demo, delete the service on Render and the instance on TiDB Cloud.

## What to expect

- The first visit after a pause takes a minute or more, because the small server has to wake up and start.
- AI work and search are slower than on the PC, because the processor is very small.
- While the demo sleeps, no planned post is sent. Later it shows "Missed".
- Uploaded files and pictures are lost when the server sleeps or starts again. The text that was read from documents stays.
- When the free amount of TiDB is used up, the demo stops until the next month. Without a card there is no bill.

## How it works

- `render.yaml`: the settings. `backend/server.py`: makes the database, updates its tables, and runs the worker beside the backend.
- `backend/app/pages.py` sends the built pages with strict security headers. `backend/app/tidb.py` has the differences with MySQL.
- The search model runs as a separate program, one at a time, because the server has little memory.

## Tested

On 2027-01-01 from the Windows PC with the real TiDB Cloud (Starter, Singapore): all database changes, the built pages,
registration, research, strategy, topics, approval, content, upload, search, a mock post, a planned post, the same post sent
twice at once, and that one company cannot see another one. The test data was removed afterwards.
On 2027-01-02 the same was tried on Render, at https://marketmind-demo-mz8t.onrender.com, without a crash. The first search took 9 seconds.
The free plan does not show how much memory is used, and many people at once were not tried. CHECK rules of the database are off on TiDB; the backend checks the same things.
