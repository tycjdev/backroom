<img src="docs/img/backroom-logo.svg" width="72" alt="" />

# Backroom

Self-hosted IT service management for teams of 5 to 500. One place for the service desk, the things IT looks after, and the changes made to them.

- **Service desk.** Incidents and requests from a portal, email or the API. Business-hours SLA clocks that pause while you wait on the requester, a request catalogue with forms, a knowledge base that suggests answers while people type, and merging for duplicates.
- **Problems and changes.** Link incidents to a problem, publish its workaround to the knowledge base, and fix it with a change. Changes go through approval, warn you about clashes and freezes, and show everything downstream they could break.
- **Assets and licences.** Devices, services and how they depend on each other. Licences with seats, renewals and costs. Warranty, renewal and refresh alerts before they bite.
- **An agent for every PC.** A small, read-only program for Windows, macOS and Linux reports hardware and installed software once a day. Backroom matches installs against the seats you pay for and shows where you're over or under.
- **Automation.** Routing rules for new tickets, and signed webhooks for Slack, Teams, Google Chat or your own systems.
- **Reports.** Desk volume, SLA attainment, backlog and time to resolve. Spend by month, unused seats and a replacement forecast.

It runs as three containers (Postgres, the web app, a background worker) on any machine with Docker.

![The Backroom home page, with sample data](docs/img/home.webp)

![What stops if one network switch fails](docs/img/impact.webp)

Watch it: [57-second promo](https://youtu.be/zZgxthYCrKo) and [the five-minute walkthrough](https://youtu.be/F2jBn4o_TDM). Written version: [tycj.dev/blog](https://tycj.dev/blog/backroom-it-help-desk-app/).

## Try it in five minutes

You need Docker with Compose.

```sh
git clone https://github.com/tycjdev/backroom.git && cd backroom
cp .env.example .env          # then set BACKROOM_DB_PASSWORD to something long
docker compose run --rm web demo
docker compose up -d --build
```

Open http://localhost:8080 and sign in as `andrea@tycjdev.example` with the password `Backroom-demo-1`. The demo is a made-up food company, TYCJdev, with 90 days of tickets, a problem under investigation, changes waiting for approval and twenty computers reporting through the agent. Every demo account uses the same password, so start again with an empty database before you put real data in:

```sh
docker compose down -v        # deletes the demo database
docker compose up -d --build  # then open Backroom and create your first admin
```

To try other roles, sign in as `marisol@` (service desk agent), `rafael@` (change approver), `bea@` (employee) or `carmina@` (auditor), all at `tycjdev.example`.

## Run it for real

Read [docs/install.md](docs/install.md). In short: put Backroom behind HTTPS, set `BACKROOM_BASE_URL`, point it at your mail server, and run the backup script every night.

| Guide | What's in it |
| --- | --- |
| [Install](docs/install.md) | Requirements, HTTPS, email in and out, first sign-in |
| [Backups and upgrades](docs/operations.md) | Nightly backups, restoring, moving between versions |
| [The agent](docs/agent.md) | What it collects, installing it on Windows, macOS and Linux, removing it |
| [Automation and the API](docs/automation.md) | Routing rules, webhooks and checking their signatures, API keys |

## How it's built

| Part | Stack |
| --- | --- |
| Server | Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Postgres 16 |
| Web app | React 19, TypeScript, Vite, TanStack Query, Radix |
| Agent | Go, standard library only, no third-party code |
| Background work | A job queue in Postgres, so there's no Redis or broker to run |

### Working on it

```sh
# server
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
export BACKROOM_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/backroom
alembic upgrade head && uvicorn backroom.main:app --reload --port 8080
pytest                         # needs a Postgres database named backroom_test

# web app (proxies /api to port 8080)
cd frontend && npm install && npm run dev

# agent
cd agent && go test ./... && sh build.sh

# click-through tests, against a running Backroom with the demo loaded
cd frontend && npx playwright install chromium && npm run e2e
```

After changing the API, run `npm run gen:api` in `frontend` to refresh the TypeScript types.

## Who made this

I'm TYCJ. I work in IT, and I'm not a software developer. Backroom was built with an AI coding assistant: I gave the direction; the AI wrote the code. Try it with the sample company first, and follow the install guide before you put real data in.

## Licence

MIT. Use it, change it, host it, sell it; keep the copyright notice. See [LICENSE](LICENSE).
