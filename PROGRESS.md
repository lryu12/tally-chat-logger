# Progress

## Current focus
Phase 7: the React app (Vite, TypeScript, ECharts) on the new API. The eval set is paused on branch eval-set

## Phases
### Phase 0: Setup
- [x] Repo, .gitignore, .env.example, README
- [x] uv project, pytest, ruff
- [x] Docker Compose with Postgres
- [x] CI workflow green
- [x] DECISIONS.md started

### Phase 1: Data foundation
- [x] Branch: phase-1-schema
- [x] Tooling decided: Alembic + psycopg 3
- [x] Migration 0001: users, raw_messages, activities, runs
- [x] insert_run (idempotent, one transaction)
- [x] Tests: duplicate insert, bad data rejected, rollback on failure
- [x] FastAPI /health endpoint that checks the database
- [x] Dockerfile, CI Postgres service
- [x] Deploy

### Phase 2: Chat logging for lifts
- [x] Telegram webhook stores raw messages (secret header, allowlist, idempotent; DECISIONS 009)
- [x] Bot replies "Saved" after storing (DECISIONS 010; confirmed live: reply received, row in Neon)
- [x] Parser output schema, validation, and to_lift_rows (unit tested)
- [x] LLM call: claude-haiku-5-5 with structured outputs (llm.py)
- [x] Background parse after "Saved"; result on raw_messages (DECISIONS 011; 'ignored' migration)
- [x] Bot replies with summary + Confirm/Cancel buttons (DECISIONS 012)
- [x] Button taps write activities + lift_sets, idempotent, owner-checked (DECISIONS 013)
- [x] Resolve names: ask when ambiguous, add new exercises with a model-suggested name (DECISIONS 015)
- [x] Verified live: parse and buttons
- [ ] Verify live that Confirm really writes to Neon (it did not until the get_conn autocommit fix, DECISIONS 016)
- [x] Lift tables migration (exercises + lift_sets; set_index counts per exercise)
- [ ] Eval set (30-50 messages) and accuracy number

### Phase 2b: Run logging by chat
- [x] Parser reads runs: distance, time or pace, optional average heart rate (DECISIONS 018)
- [x] Migration: nullable heart rate on runs
- [x] Confirm writes a run (activities + runs) through insert_run; verified live
- [x] A bare m:ss is read as a pace when it cannot be a time
- [ ] Eval cases for runs (the eval harness is on branch eval-set, not yet merged)

### Phase 3: Backfill from notes (skipped for now)
### Phase 4: Strava ingestion (deferred: the API needs a Strava subscription)
### Phase 5: LeetCode and spaced repetition
### Phase 6: Stats layer (shared by the dashboard and, later, chat commands)
- [x] Decide definitions: run PR by distance bucket, improvement %, lift PR / estimated 1RM, what a "week" is (DECISIONS 021)
- [x] Stats module `stats.py`: runs (weeks, PRs, improvement) and per-exercise lifts (sessions, PRs, improvement, weekly volume), with tests
- [x] `users.timezone` defaults to America/Vancouver (the column already existed as UTC)
- [x] Time zone follows the browser, and weekly goals are settings with a Settings page (DECISIONS 024). Needs `alembic upgrade head` on Neon before deploy

### Phase 7: Web dashboard (dark, clean, visual)
- [x] Design decisions: React + Vite + ECharts on a JSON API served by FastAPI, a login link from the bot, per-exercise lifts, a dark glass look (DECISIONS 020)
- [x] Static mock built: `design/dashboard-mock.html` (open it in a browser; sample data only)
- [x] Mock approved: dark ink-blue glass cards with a weekly goals ring (DECISIONS 020)
- [x] React app scaffold (Vite, TypeScript, Tailwind tokens from the mock, generated API types, login gate, first live numbers), served by FastAPI, with a multi-stage Docker build and CI (DECISIONS 023)
- [x] Weekly ring, week strip and stat cards with sparklines on real data; hash-routed nav (#/runs)
- [ ] History in the nav
- [x] Login by `/dashboard` link (one-time, two-step, signed cookie) and a JSON API under /api over the stats module (DECISIONS 022)
- [x] Deployed and verified live: the link, the login button, and /api/overview with real data
- [x] Lifts overview (biggest gain, volume change, strength change, weekly volume, ranking), exercises by frequency (DECISIONS 025); goal ring adjustable on the dashboard
- [ ] AI insight card
- [x] Runs: graphs by distance, pace, and time (4W/12W/6M); PR and improvement cards
- [x] Lifts: a card per exercise, est. 1RM over weekly volume (12W/6M/1Y), facts (best, heaviest, 4-week change, sessions)

### Later: chat commands and the AI secretary
- [ ] Text commands on the same stats layer: "week summary", "run 5k pr"
- [ ] Long term: an AI secretary for self-improvement data (an LLM choosing among the defined queries)

### Phase 8 (optional): Music x running
### Phase 9: Hardening and README polish
### Phase 10: Brand work (Notion adapter)

## Open questions
- Real Render cold start time (not yet measured; record in DECISIONS 008)
- Neon's policy for inactive free projects (unverified)
- No pg_dump backup yet
- Pending rows from a dead background task have no retry yet
- Nothing remembers my exercise choices ("bench" asks every time): an exercise_aliases table is the fix
- Ambiguity has no "none of these" button; cancel and reword
- Confirm uses received_at as occurred_at; a workout logged late lands on the wrong day
- docker compose `migrate` service needs a rebuild to see newer migrations

## Log
- 2026-10-21: created this file
- 2026-10-27: webhook stores raw messages and replies "Saved" on Render + Neon
- 2026-10-28: lift tables migration merged and applied to Neon
- 2026-12-17: parser schema, LLM call, and background parsing done and tested locally; storage decision in DECISIONS 011
- 2026-12-17: confirm buttons and DB write done and tested locally (DECISIONS 012, 013)
- 2026-12-17: live on Render + Neon. First deploy needed a valid ANTHROPIC_API_KEY and the webhook re-registered with callback_query (scripts/set_webhook.sh)
- 2026-12-18: ambiguity and new-exercise flow built (DECISIONS 015); not yet deployed
- 2026-12-18: found that confirm/cancel/add/pick taps were never committed (tables empty); fixed by autocommit in get_conn, DECISIONS 016. Workouts confirmed before the fix were not saved and must be resent
- 2026-12-26: Strava deferred (needs a subscription); backfill skipped; run logging by chat is next
- 2026-12-26: run logging by chat shipped (PR #12) and verified live; README rewritten to match
- 2026-12-26: direction set: dashboard first, chat commands later on one stats layer (DECISIONS 019)
- 2026-12-26: dashboard stack and look decided (DECISIONS 020): React + ECharts on a JSON API, per-exercise lifts, dark glass UI
- 2026-12-26: stats layer built and tested (DECISIONS 021); next is a static mock of the dashboard look
- 2026-12-26: dark glass dashboard mock built and checked at desktop and phone widths; waiting on feedback
- 2026-12-26: dashboard login and data API built and tested locally (DECISIONS 022); not yet deployed
- 2026-12-27: login and API deployed and verified live; mock approved, with Tailwind chosen for the React app
- 2026-12-27: React app scaffold built and tested (43 front-end tests); FastAPI serves it; Docker image and CI updated
- 2026-12-30: weekly ring, stat cards and the Runs page built and checked visually at desktop and phone widths (63 front-end tests); not committed yet
- 2026-12-30: Lifts page built and checked visually at desktop and phone widths (72 front-end tests); no sparklines on the exercise cards yet
- 2026-12-31: time zone follows the browser; weekly goals are settings (DECISIONS 024); migration 7c1e5a90b3d2 not yet applied to Neon
- 2027-01-01: Lifts page leads with overall numbers and orders exercises by frequency (DECISIONS 025); the goal ring can be adjusted from the dashboard
