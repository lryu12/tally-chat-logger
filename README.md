# Tally

A Telegram bot that turns plain-text lift and run messages into structured, queryable
data. An LLM reads the message, you confirm what it understood, and only then is
anything written to your history.

```
You:  bench 155x5x3
Bot:  Saved
Bot:  Log this?
      bench_press — 155 lb × 5, 3 sets          [Confirm] [Cancel]
You:  (taps Confirm)
Bot:  Logged ✓

You:  5k 5:43pace
Bot:  Log this?
      Run — 5 km in 28:35 (5:43/km)             [Confirm] [Cancel]
```

**Status:** lift and run logging work end to end (live on Render + Neon). Next: a
dashboard. See [PROGRESS.md](PROGRESS.md).

## What it does today
- Understands lifting shorthand: `155x5x3` (weight × reps × sets), kg or lb,
  abbreviations like `db`, `bb`, `rdl`, and names at the end of the message.
- Asks instead of guessing: `bench` could be barbell or dumbbell, so it shows a
  button for each. New exercises are offered with a suggested name and an Add button.
- Logs runs from a distance plus a time or a pace (`ran 5k in 27:40`, `5k 5:43pace`,
  `3.1 mi @ 9:15`), with an optional average heart rate. Pace is converted to a time
  in code, distances default to km, and a bare `m:ss` that would be an impossible time
  is read as a pace.
- Never writes to your history until you tap Confirm. The LLM proposes; you decide.
- Keeps every message you send, even ones it can't parse, so nothing is lost.
- Send `/dashboard` and the bot replies with a one-time login link (it works once and
  expires in 5 minutes). Behind that login is a JSON API for the dashboard: an overview
  of the week, run series with PRs and improvement, and a view per exercise. The page
  itself is next.

## How it works
```
Telegram ──▶ POST /telegram/webhook ──▶ verify secret + allowlist
                    │
                    ├─ save the raw message (idempotent) ──▶ reply "Saved"
                    └─ background task: Claude Haiku → validated JSON → store as a draft
                                           │
                       "Log this? [Confirm]" ◀┘
                                           │ tap
        one transaction: mark confirmed + insert activity + insert lift_sets
```
- **Raw first.** A message is stored before anything else happens, with a unique key
  on chat id and message id, so Telegram's retries can't create duplicates.
- **The model only reads.** Structured outputs return a fixed JSON shape, which is
  validated again in code. Unit conversion and set counting are plain code.
- **Names are checked.** Every exercise the model returns is compared against the
  known list; anything it invents is treated as new, not trusted.
- **Failures are honest.** If the API is down the message stays `pending` and the bot
  says so; only unusable model output is marked `failed`.

The reasoning behind each of these is in [DECISIONS.md](DECISIONS.md).

## Tech stack
Python 3.13 · FastAPI · Postgres 17 · psycopg 3 · Alembic (hand-written SQL
migrations) · pydantic · Anthropic API (Claude Haiku 5.5, structured outputs) ·
Telegram Bot API · React 19 · TypeScript · Vite · Tailwind · TanStack Query · ECharts ·
Docker · GitHub Actions · uv · ruff · pytest · Vitest.
Deployed on Render (app) and Neon (Postgres), both free tier.

## Getting started
Prerequisites: [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync
cp .env.example .env                           # the database values work as-is for local dev
docker compose up -d db                        # Postgres only
uv run --env-file .env alembic upgrade head    # create the tables
uv run --env-file .env pytest
```

The tests run against a real Postgres, because the behavior they check (unique keys,
`ON CONFLICT`, transactions) lives in the database. Anthropic and Telegram are faked,
so the tests need no API keys and cost nothing.

## Running the bot yourself
Fill in the rest of `.env`:

| Variable | What it is |
|---|---|
| `DATABASE_URL` | Postgres connection string |
| `ANTHROPIC_API_KEY` | key for the parser |
| `TELEGRAM_BOT_TOKEN` | from @BotFather |
| `TELEGRAM_WEBHOOK_SECRET` | any long random string; Telegram sends it back on every request |
| `TELEGRAM_ALLOWED_USER_IDS` | comma-separated Telegram user ids allowed to use the bot |
| `SESSION_SECRET` | signs the dashboard login cookie; at least 32 random characters, or dashboard login is off (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) |
| `PUBLIC_BASE_URL` | where the app is reachable, such as `https://your-app.onrender.com`; the `/dashboard` link is built from it |

```bash
uv run --env-file .env uvicorn tally_chat_logger.app:app --reload
scripts/set_webhook.sh https://<your-public-host>/telegram/webhook
```

To work on the dashboard, run the API and the app side by side (Vite forwards `/api` and
`/auth` to FastAPI, so the login cookie works like it does in production):

```bash
uv run --env-file .env uvicorn tally_chat_logger.app:app --reload   # API on :8000
cd web && npm install && npm run dev                                # app on :5173
```

To see the dashboard change as you edit it, on made-up data (your real data is never touched):

```bash
uv run --env-file .env python scripts/dev_preview.py
```

It makes a separate `tally_demo` database, fills it with sample runs and lifts, starts both
servers, and prints a one-time login link. Ctrl-C stops them.

The app's API types are generated from the Python models. After changing a response model:
`uv run python scripts/export_openapi.py && (cd web && npm run types)`.

Telegram needs a public HTTPS URL, so locally you'll need a tunnel. When a change adds
a migration, run `alembic upgrade head` against the production database *before*
deploying (see DECISIONS 008).

## Project layout
```
src/tally_chat_logger/
  app.py          webhook endpoint, secret + allowlist checks, button taps
  dashboard.py    login pages, the session check, /api/me
  api.py          the dashboard's JSON endpoints, over stats.py
  stats.py        PRs, improvement, weekly totals, per-exercise lift numbers
  auth.py         one-time login tokens and signed session cookies
  deps.py         shared dependencies (database connection, clock, allowlist)
  frontend.py     serves the built dashboard (web/dist) from the same app
  llm.py          the Anthropic call; maps failures to ParseError / ParseUnavailable
  parsing.py      the validated schema the model must return; set expansion and
                  run conversion (units, pace to time, plausibility)
  processing.py   background parse: load known exercises, call the model, store the draft
  replies.py      what the bot says and which buttons it shows (pure functions)
  confirm.py      Confirm / Cancel / Add / Pick: the database writes behind each button
  telegram.py     outbound Telegram calls
  db.py           connection helper
  activities.py   insert_run: the idempotent run insert that Confirm writes through
web/              the dashboard: React, TypeScript, Tailwind (src/api/schema.d.ts is generated)
migrations/       Alembic revisions (plain SQL)
tests/            unit and database tests
scripts/          set_webhook.sh, export_openapi.py
```

## CI
GitHub Actions runs on every pull request and on pushes to `main`: install from the
lockfile, `ruff check`, apply every migration to a fresh Postgres 17 service
container, run the Python tests, then for the dashboard: check the generated API types
are current, type-check, run the front-end tests, and build.

## Roadmap
- A dark, chart-driven dashboard (React and ECharts on a JSON API): runs by distance, pace,
  and time with PRs and improvement; a view per lift
- Chat commands on the same stats ("week summary", "run 5k pr")
- Longer term: an AI secretary for your self-improvement data
- Strava ingestion (deferred: the API needs a Strava subscription)
- LeetCode logging with spaced repetition
- A labelled eval set to measure parser accuracy and compare models

## Design decisions
[DECISIONS.md](DECISIONS.md) records the choices and what would make me revisit them:
why Postgres with a shared `activities` table, how webhook retries stay safe, why
storage is raw-first, how a confirm tap is made atomic, and how the parser handles
ambiguous and new exercise names, and how run text becomes distance and duration.
