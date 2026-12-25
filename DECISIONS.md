## 001: Database choice
Date: 2026-10-19
**Context:** I need relational storage for activities, constraints to prevent duplicates, and room for raw JSON payloads.
**Decision:** Postgres.
**Alternatives considered:** SQLite (simpler, but weaker for a deployed multi-connection service), MongoDB (flexible documents, but my analytics are aggregations, joins, and window functions which are natural in SQL).
**Why:** JSONB handles varying payloads, and unique constraints make idempotency possible (e.g. raw payloads from Strava events and parser output).
**Tradeoffs:** More setup than SQLite, and I need Docker for local development, tiny bit of network latency.

## 002: Table organization
Date: 2026-10-19
**Context:** How to organize the data for new potential event types.
**Decision:** A shared activities table plus typed detail tables (runs, lift_sets, and so on).
**Alternatives considered:** Generic events table, separate typed tables with no sharedd (no single place for idempotency, and timeline needs a UNION).
**Why:** Few and stable activity types (runs, lifts, leetcode solves with clear shapes), efficient analytics (typed tables make pace trends, volume per exercise simple and database reject bad data).
**Tradeoffs:** A new activity type means new detail table, where generic desin needed is none.
***Revisit when:*** different activities get added.

## 003: Telegram as the chat interface
Date: 2026-10-19
**Context:** I need a low-friction way to log from my phone.
**Decision:** Telegram.
**Alternatives considered:** My own web chat UI (repetitive work, not much learning opportunities), DiscordAPI (To read ordinary messages like "ran 5k, 27:40", has to hold an always-on Gateway WebSocket connection).
**Why:** No long-lived connection to manage and webhooks fit a plain FastAPI endpoint, and mobile app and notifications come for free.
**Tradeoffs:** Messages aren't end-to-end encrypted and pass through Telegram's servers, which is unfavorable for personal data. 


## 004: Parse with an LLM and confirm before saving
Date 2026-10-19
**Context:** I need a way to insert data entries from user input.
**Decisions:** Parse with LLM and confirm before entry.
**Alternatives considered:** Fixed command forms (deterministic but defeats purpose of innovative way of logging), Regex rule-based parsing (rules will keep growing as application expands).
**Why:** Easy to forget or get lazy about logging, so make it conversational.
**Tradeoffs:** Cost per message, latency, API dependence, non-deterministic output.

## 005: Database migration tool
Date: 2026-10-19
**Context:** I need versioned, reproducible schema changes that apply the same way on my laptop, in CI, and on the deployed database.
**Decision:** Alembic, with migrations written as hand-written SQL (`op.execute`). No ORM models or autogenerate.
**Alternatives considered:** Jetbase (plain SQL-file migrations with locking and checksums, but newer and with a smaller community), SQLAlchemy `create_all` (no history, and it can't safely alter existing tables), plain `.sql` files with my own runner (simple, but I'd build version tracking, ordering, and rollback myself).
**Why:** Widely used in Python, so it's familiar to teams. It gives me a revision history with upgrade/downgrade, and it works with raw SQL, so I practice SQL directly.
**Tradeoffs:** It pulls in SQLAlchemy just for migrations, needs some config (`env.py`, driver URL prefix), and I write both upgrade and downgrade by hand. Downgrades can't restore dropped data.
**Revisit when:** I adopt SQLAlchemy models (autogenerate becomes useful), or the config overhead outweighs the benefits.

## 006: Database access layer
Date: 2026-10-19
**Context:** The app needs to read and write Postgres, including a transactional insert across `activities` and `runs` with idempotency via `ON CONFLICT`.
**Decision:** psycopg 3 with hand-written SQL. No ORM for now.
**Alternatives considered:** SQLAlchemy ORM (less SQL to write, but more abstraction between me and the queries I want to learn), SQLAlchemy Core (a middle ground), asyncpg (async-only and Postgres-specific, with a different API), psycopg2 (the older generation; psycopg 3 is its actively developed successor).
**Why:** The SQL is visible and easy to test and explain. psycopg 3 supports parameterized queries, explicit transactions, row factories (`dict_row`, `class_row`), JSONB handling, and pooling (`psycopg_pool`). It supports sync and async, so I can switch later, and it's the same driver Alembic uses through `postgresql+psycopg`.
**Tradeoffs:** SQL lives in strings, so mistakes appear at runtime, not at lint time. I map rows to objects myself, and boilerplate grows with the number of queries. I must always use parameter placeholders and never build SQL with f-strings (SQL injection). Pool and transaction handling is my job.
**Revisit when:** repetitive CRUD code piles up, at which point SQLAlchemy Core could cut boilerplate.

## 007: Sync route handlers (`def`) over async
Date: 2026-10-21
**Context:** FastAPI runs `async def` routes on the event loop and plain `def` routes in a threadpool. My database layer (`connect()`, `insert_run`, the test fixtures) is synchronous psycopg.
**Decision:** Plain `def` route handlers with sync psycopg.
**Alternatives considered:** `async def` routes with psycopg's `AsyncConnection` (far higher concurrency ceiling, but it means rewriting the db layer and fixtures, and one blocking call inside an `async def` freezes every request).
**Why:** The existing code is sync, and FastAPI contains blocking calls in worker threads (about 40 by default), which is well above the load of a personal logger with a handful of users. Blocking is hard to get wrong this way.
**Tradeoffs:** The ceiling is about 40 simultaneous requests, and each request waiting on the database or an external API holds a thread. Moving to async later means changing the db layer and tests together.
**Revisit when:** the app grows past what the threadpool can handle, or I need to call external APIs (Telegram, Strava, the LLM) in parallel within one request.

## 008: Free hosting: Render for the app, Neon for Postgres
Date: 2026-10-24
**Context:** I need to deploy the app (Telegram webhook plus FastAPI) and a Postgres database for $0. My priorities, from most to least important: stay free, then the bot answering instantly, then data never disappearing.
**Decision:** Run the Docker image on Render's free web service in Ohio, with Neon's free Postgres in AWS US East 2 (Ohio). Run `alembic upgrade head` manually from my machine against Neon before each deploy, and keep the container's `CMD` limited to starting uvicorn.
**Alternatives considered:** Render Postgres (a third-party source says free databases expire after 30 days; unverified), Supabase (a third-party source says free projects pause after 7 idle days; unverified), Fly.io and Railway (roughly $5/month, so not free), migrations in the container's startup command (a failed migration would crash the app, and with no SSH it is hard to debug).
**Why:** Neon's free plan (from their signup page) gives 1 GB, scales to zero, and has 10 branches, which fits this data size. Putting the database on a separate host avoids tying its lifetime to a free app host. Both are in Ohio, so queries stay low-latency. Render's free tier (from their page) has no one-off jobs, so there is no place to run a separate migrate step there. Manual migrations keep schema changes a deliberate step.
**Tradeoffs:** The free app spins down when idle, so the first message after a quiet period is slow (0.1 CPU, 512 MB RAM). Telegram retries failed webhooks, and `UNIQUE (channel, external_id)` on `raw_messages` makes redelivery safe. No SSH or persistent disk, so logs in the Render dashboard are the only window in. Free-tier retention is not guaranteed, and I have not verified Neon's policy for inactive projects, so I need my own `pg_dump` backups. Migrating by hand is a step I can forget.
**Migration order rule:** adding a column or table: migrate first, then deploy. Removing something: deploy first, then migrate. Renaming or changing a type: expand and contract across separate releases. With a single instance and one user I can accept a brief mismatch during a deploy.
**Revisit when:** the data starts to matter more than the cost, cold starts become annoying, I want migrations automated in CI, or I scale beyond one instance (the startup-migration race returns).

## 009: Telegram message identity, edits, and access control
Date: 2026-10-24
**Context:** The webhook stores each incoming message in `raw_messages`, which is unique on `(channel, external_id)`. A Telegram update carries `update_id` (unique per update) and `message.message_id` (unique only within one chat). A Telegram bot is publicly searchable, so anyone can message it or call its webhook URL.
**Decision:** `external_id` is `"{chat_id}:{message_id}"`. Version 1 handles `message` updates only and ignores `edited_message`. The webhook checks the `X-Telegram-Bot-Api-Secret-Token` header against a secret, then checks the sender's Telegram user id against an allowlist from an env var. Failing the secret check returns 401. Failing the allowlist returns 200 and stores nothing.
**Alternatives considered:** `update_id` as the id (an edit would arrive as a new row, so one message could be stored twice), `message_id` alone (collides across chats, and an edit would be silently dropped by `ON CONFLICT DO NOTHING`), handling edits in version 1 (needs a rule for what happens to an activity already confirmed from the original text).
**Why:** The composite id is stable across Telegram's retries, so redelivery is a no-op, and it stays unique if I ever add a second user or a group. Ignoring edits keeps raw storage append-only. Returning 200 to non-allowlisted senders avoids Telegram retrying and avoids telling strangers anything.
**Tradeoffs:** A corrected message is not picked up, so I resend instead of editing. The allowlist and secret are env vars I must set on Render and locally.
**Revisit when:** I find myself editing messages. The likely design is to store each edit as a new `raw_messages` row keyed by `update_id` and re-run the confirm step.

## 010: Replying to Telegram messages
Date: 2026-10-26
**Context:** After the webhook stores a message, the bot should confirm it. Telegram has no reply channel for a webhook, so a reply is either a separate API call or a JSON body returned from the webhook. It is also the first outbound call from the app, and it carries the bot token.
**Decision:** A separate `sendMessage` call using `httpx`, made after the transaction commits and on every delivery, including duplicates. If the call fails, the route returns 502 so Telegram redelivers the update. Error messages and logs never contain the token (the URL contains it).
**Alternatives considered:** Replying inside the webhook response (no extra call and no token in code, but I can't see whether it was delivered or send more than one message, and the confirm flow in 004 will need the separate call anyway), `python-telegram-bot` (brings its own update loop, which overlaps with FastAPI), `BackgroundTasks` (faster response, but failures are silent and it is harder to test), replying only when the row is new (a failed reply would never be retried, because the retry looks like a duplicate), returning 200 on a failed reply (a failure would go unnoticed and nothing would retry it).
**Why:** The stored message is already committed before the reply, so a failed reply loses no data, and a 502 only makes Telegram retry. The `ON CONFLICT` on `raw_messages` makes the retry safe, and replying on every delivery makes the retry useful. `httpx` is already a dependency and a single POST needs no framework. A 5-second timeout stops a hung call from holding a thread and a database connection.
**Tradeoffs:** A rare duplicate "Saved" if the reply succeeds but the response is lost. A permanently broken token (revoked or missing on Render) makes Telegram retry for about a day. Each webhook request now waits on Telegram's API. `httpx` error text includes the URL, so every error from `send_message` is rewrapped with a fixed message and `from None`, and a test checks that the token never appears in the traceback.
**Revisit when:** the LLM parser adds slow work after the acknowledgement (move the work or the reply to a background task or queue), I need buttons or message edits for the confirm step, or duplicate replies become annoying (store a `replied_at` on `raw_messages`).

## 011: Store parse results on `raw_messages`; parse in a background task
Date: 2026-12-17
**Context:** The LLM parser needs somewhere to keep its output between "parsed" and "confirmed", and it must not delay the "Saved" reply (010 flagged this). `raw_messages` already has `parse_status` (`pending`, `parsed`, `confirmed`, `rejected`, `failed`) and `parse_result jsonb`.
**Decision:** Use those columns as they are: one parse per message, the latest result overwrites. The webhook stores and replies as today, then a FastAPI `BackgroundTask` loads the known exercises, calls the model, and writes `parsed` or `failed` with a guarded `UPDATE ... WHERE parse_status = 'pending'`. The task opens its own connection and never holds a transaction open across the LLM call.
**Alternatives considered:** A separate `parses` table (append-only history, with model, prompt version, and error per attempt; more migration, a join everywhere, and status in two places), parsing inline in the webhook (a slow call delays the ack and invites Telegram retries), a queue or worker (new infrastructure for one user).
**Why:** The columns and status machine already exist, so there's no migration. One row per message keeps idempotency (`UNIQUE (channel, external_id)`) and the confirm-button lookup simple. A message the task never finished stays `pending`, so it can be found and retried.
**Tradeoffs:** No history of re-parses and no record of model, prompt version, tokens, or latency per attempt. `parse_result` is untyped jsonb, so a later change to `ParsedWorkout` can leave old rows that no longer validate; the app validates on read. A process death mid-task loses the in-flight parse until something retries `pending` rows. A retry racing the original task can call the model twice; the guarded `UPDATE` keeps the row consistent.
**Revisit when:** there are more users, I want to compare prompt versions (the eval set may force this), or I need per-attempt cost and error data. The likely design is an append-only `parses` table backfilled from `parse_result`.

## 012: Bot reply wording lives in `replies.py`, apart from the Telegram client
Date: 2026-12-17
**Context:** After a parse, the bot replies with a summary and Confirm/Cancel buttons, or a note when the parse failed, found an unknown exercise, or wasn't a lift. Something has to build that text and keyboard, and `send_message` in `telegram.py` already delivers messages.
**Decision:** `replies.py` holds pure functions (`summarize`, `confirm_keyboard`, `reply_for_parse`) that return the text and keyboard. `processing.py` calls them and hands the result to `send_message`, which only gains an optional `reply_markup` passthrough. The button data is `confirm:<raw_message_id>` / `cancel:<raw_message_id>`, so the server loads the workout from the row and never trusts workout data from the client.
**Alternatives considered:** Putting the formatting in `processing.py` (one fewer file, but wording and branching get mixed into the worker that also does DB writes and the LLM call), putting it in `telegram.py` (the Bot API client would then depend on the parsing types), carrying the workout in `callback_data` (Telegram caps it at 64 bytes, and a forged callback could write arbitrary data).
**Why:** The wording and the per-outcome branching are plain functions of their inputs, so they are unit-tested without a network, a database, or a mocked HTTP layer. `telegram.py` stays a generic client. I expect this module to grow (confirm results, the add-exercise flow, message edits), and it's easier to grow in its own file.
**Tradeoffs:** One more module for about 40 lines today. A reader follows three files (`processing.py`, `replies.py`, `telegram.py`) to trace one reply.
**Revisit when:** the module stays tiny and only `processing.py` uses it (fold it in), or reply wording needs per-user language or templates.

## 013: Confirming a parse: button data is a row id, the status flip is the guard
Date: 2026-12-17
**Context:** Tapping Confirm must turn a parsed workout into an `activities` row plus `lift_sets`, exactly once, and only for the right user. Telegram delivers taps as `callback_query` updates to the same webhook, and taps can be repeated or redelivered.
**Decision:** The button data is `confirm:<raw_message_id>` / `cancel:<raw_message_id>`; the workout is loaded from `parse_result` on that row, never from the client. `confirm_workout` runs in one transaction that first flips `parse_status` `parsed` to `confirmed` (`WHERE id AND user_id AND parse_status = 'parsed'`), then writes the activity and sets, so only one caller can win and a double tap changes nothing. The tapper must pass the same secret header and allowlist as messages, and must own the row. `occurred_at` is the message's `received_at`. After the commit the route answers the tap and edits the message (which removes the buttons); if that fails it returns 502 so Telegram redelivers, and the redelivery finds the row already handled and still fixes the message. A returned exercise name that is not in the known list is treated as unmatched at parse time.
**Alternatives considered:** Carrying the workout in `callback_data` (64-byte cap, and a forged callback could write arbitrary data), a select-then-insert with a lock (more code than one guarded `UPDATE`), answering the tap before writing (a failed write would leave a "Logged" toast over nothing), trusting the structured output to only return known names (it fixes the shape, not the values).
**Why:** The guarded `UPDATE` makes idempotency a property of the data, in the same style as 011. Checking ownership costs one extra `AND` and closes a hole that only appears with a second user.
**Tradeoffs:** `occurred_at` is wrong for a workout logged days later. An exercise the model invents or the user mistypes can't be confirmed until the add-exercise flow exists. A crash after the commit but before the edit leaves buttons showing until the next tap (which then says "Already handled"). A stored `parse_result` that no longer validates after a `ParsedWorkout` change fails the confirm with a "couldn't save" toast.
**Revisit when:** I log workouts after the fact (extract a date in the parser), the unknown-exercise flow lands, or a second user exists (re-check the allowlist and ownership story).

## 014: A failed API call leaves the row pending; only bad output marks it failed
Date: 2026-12-17
**Context:** The first live run failed with `AuthenticationError` (a bad key on Render). The row was marked `failed` and the bot told me to reword a message that was fine. Any outage, rate limit, or billing problem would have done the same, blaming the message for a problem on my side.
**Decision:** `llm.py` raises `ParseUnavailable` (a subclass of `ParseError`) for any `anthropic.APIError`; refusals, cut-off output, and validation failures stay a plain `ParseError`. On `ParseUnavailable`, `processing.py` leaves the row `pending`, logs the error type, and tells the user "I can't read messages right now... send it again in a bit." Only a plain `ParseError` becomes `failed`, with the reword hint. A missing or empty `ANTHROPIC_API_KEY` is checked before the SDK is built and raises `ParseUnavailable` too: the SDK's own error for it is a bare `TypeError` that would otherwise be swallowed by the background task, leaving the user with no reply at all.
**Alternatives considered:** Marking every error `failed` (what I had: wrong status, wrong message), a new `retry` status (another migration for a state `pending` already means), retrying inside the task with backoff (the SDK already retries 429s and 5xx twice, and a long sleep holds a thread).
**Why:** `pending` already means "needs work", so a retry job can later find these rows with one query, and `failed` keeps meaning "the model's answer was unusable". The user hears the true cause.
**Tradeoffs:** Rows stay `pending` through an outage and nothing retries them yet (PROGRESS open question), so the user resends and gets a new row; the old one remains `pending`. A Telegram redelivery of the same message re-runs the parse and sends the notice again. 400-level errors that are my fault (a bad request, no credits) are also treated as "unavailable", because the user can do nothing about them either.
**Revisit when:** outages become common enough to want a retry job over `pending` rows, or I want to tell the user apart "try again later" from "the bot is misconfigured".

## 015: Resolving exercise names: matched, ambiguous (ask), or new (model suggests)
Date: 2026-12-18
**Context:** The parser could only return a known exercise name or nothing. "bench" silently became the barbell bench press when I might have meant dumbbell, and a new exercise would have been named from whatever I typed ("db bench" and "dumbbell bench" becoming two exercises).
**Decision:** `ParsedExercise` gains `candidates` and `suggested_name`. An exercise is matched (`name` is a known name), ambiguous (`name` is null, two or more known `candidates`), or new (`name` is null, with a canonical `suggested_name`, falling back to a slug of what I typed). The bot follows the first unresolved exercise: ambiguous ones get a button per candidate (`pick:<row>:<exercise>:<candidate>`), then new ones get Add/Cancel (`add:<row>`), and Confirm appears only when every name is resolved. All state lives in `parse_result` and every tap is idempotent. `_clean_exercises` checks every model-returned name against the known list: unknown names become unresolved, candidates keep only known names (deduplicated), and fewer than two left means new. `suggested_name` is only a hint and always goes through `exercise_slug` before it reaches `exercises`. Button data carries a row id and indexes, and the server reads names from the stored row.
**Alternatives considered:** A slug of what I typed for new exercises (no schema change, but "db bench" and "dumbbell bench" drift apart), an `exercise_aliases` table that remembers my choices (the best long-term fix, but a migration and a place to write aliases before I know which abbreviations recur), a "none of these, add new" button on ambiguity (cancel and reword is enough for now), trusting the model to only return known names (structured output fixes the shape, not the values).
**Why:** The model already sees the known list on every parse, and it reads abbreviations well, so most synonyms resolve to an existing exercise with no new machinery. Asking only when it is genuinely unsure keeps the common case to one tap. Checked live: "bench" asks, "db bench" and "dumbbell bench" both match `dumbbell_bench_press`, and a new "db bench" is suggested as `dumbbell_bench_press`.
**Tradeoffs:** More schema for the model to get right, and the behavior depends on the prompt and on how many exercises are known (7 live messages are not an accuracy number; the eval set should cover this). The model can still pick wrongly without asking. A suggested name I dislike can only be cancelled, not edited. Nothing remembers my choices, so "bench" asks every time.
**Revisit when:** the same shorthand keeps asking (add the aliases table), I want "none of these" on ambiguity, or the eval shows the model guessing instead of asking.

## 016: Request connections run in autocommit
Date: 2026-12-18
**Context:** Confirm, Cancel, Add, and pick taps replied "Logged ✓" but wrote nothing: `activities` and `lift_sets` stayed empty. The route ran a plain `SELECT` on `users` first, which opens a transaction implicitly in psycopg's default mode. The `with conn.transaction():` inside `confirm_workout` then became a savepoint instead of the outermost block, so nothing committed, and `get_conn` closing the connection rolled it all back. Storing a message worked only because its `transaction()` block was the first thing on the connection.
**Decision:** `get_conn` sets `autocommit = True`, as `parse_in_background` already does. Every `with conn.transaction():` is then the outermost block and commits when it exits; nothing outside such a block is ever left uncommitted. `tests/test_commit_semantics.py` posts real requests through the real `get_conn` and checks the result from a second connection.
**Alternatives considered:** Committing explicitly at the end of the route (easy to forget in the next route, and the 502-after-write path needs the commit to have happened before the exception), committing in `get_conn` after the `yield` (needs rollback-on-error rules that fight the 502 redelivery design in 010 and 013), moving the `users` lookup inside the transaction block (fixes this route and leaves the trap for the next).
**Why:** One setting makes the code mean what it reads like. The transaction blocks already mark exactly which statements belong together.
**Tradeoffs:** Statements outside a `transaction()` block now commit individually, so any multi-statement write must use a block (all current ones do). The shared test connection is always inside a transaction, so ordinary webhook tests cannot see a missing commit; only the second-connection tests can.
**Revisit when:** a route needs several transaction blocks to be atomic together (open one outer block there), or I add a connection pool with its own commit rules.

## 018: Run logging by chat: the model reads, code converts, pace is never stored
Date: 2026-12-26
**Context:** Strava needs a paid subscription for its API, so runs are logged by chat instead: distance, time or pace, and an optional heart rate. The `runs` table already had `distance_m` and `duration_s`, and `insert_run` was already idempotent.
**Decision:** `ParsedWorkout.kind` gains `"run"`, with a `ParsedRun` (distance and its unit, time, pace and its unit, average heart rate). Times stay as written (`"27:40"`, `"1:05:30"`); code parses them strictly (`parse_clock`) and converts everything (`to_run_values`): km and miles to metres, pace times distance to a duration. An unstated distance unit means kilometres (`DEFAULT_RUN_UNIT`, my answer); a pace with no unit follows the distance's unit; with both a time and a pace the time wins. The model is unreliable about whether a bare `m:ss` is a time or a pace (it read `5k 5:43` as a 5:43 5k), so `to_run_values` checks plausibility: when exactly one is given and its reading implies a pace outside 2:30 to 20:00 per km, the same number is read the other way if that is believable, and the run is rejected if neither reading is. The only schema change is a nullable `runs.avg_heart_rate smallint` with a CHECK of 30 to 250. Pace is not stored: it is duration divided by distance, so a stored one could disagree. Confirm writes through `insert_run` (`source='telegram'`, `external_id` from the message), inside the same guarded transaction as lifts. A run that parses but cannot be converted (say, a distance that rounds to zero) is marked `failed` at parse time, so it never gets a Confirm button that cannot work. One message is one activity: a message mixing a run and a lift is `other` and not logged.
**Alternatives considered:** The model returning seconds and metres (it would do the arithmetic and a slip would be silent), storing pace as a column (redundant and able to drift), several activities per message (a bigger schema and reply flow), defaulting to miles (not what I use), Strava ingestion (needs a paid subscription).
**Why:** It is the same split as lifts: the model reads, code does the arithmetic, and the Confirm summary shows what was understood (distance, time, pace, heart rate) before anything is written. Strict clock parsing means `27` is rejected instead of guessed.
**Tradeoffs:** `occurred_at` is when the message arrived, so a run logged the next day lands on the wrong day. A distance with no time or pace (`ran 5k`) fails with the generic "try rewording" reply, which does not say a time is missing. A mixed message is not logged and the reply does not say why beyond "one per message". Only an average heart rate is kept. The pace bounds rule out sprints under about 400 m, and a time-versus-pace guess that is wrong but still believable (`5k 15:00` could be either) is only caught by reading the summary line. A miles message with no unit is read as kilometres, and only the summary line shows it.
**Revisit when:** I log runs after the fact (extract a date), the "missing time" case comes up often (say so in the reply), I want several activities per message, or I add run cases to the eval set (the parser was only spot-checked live on ten messages).

## 019: Dashboard first, chat commands later, one stats layer for both; the end goal is an AI secretary
Date: 2026-12-26
**Context:** Logging works for lifts and runs by chat. What is missing is seeing the data. I want a web dashboard first, and later chat commands such as "week summary" or "run 5k pr" that answer in text. The longer-term goal of the whole app is an AI secretary for my self-improvement data.
**Decision:** Build the web dashboard first, dark and clean, with real charts. Runs: graphs by distance, by pace, and by time, plus statistics such as personal records and improvement percentage. Lifts: broken down by exercise group, with a graph and summary for each. Chat commands come after, and both surfaces read from one shared stats module (queries and definitions of "PR", "improvement", "week" live in one place), so the dashboard and the bot cannot disagree. Look: sleek, dark, minimal, calm, in the spirit of Serene AI (reference still to be pinned down with a screenshot).
**Alternatives considered:** Chat commands first (cheap, but text is a poor way to see trends, and it would define the stats in a throwaway place), a separate JavaScript front end (more to build and host for one user), computing stats separately in the dashboard and in the bot (two definitions that drift).
**Why:** Trends over weeks are what charts are for, and building the stats layer for the dashboard gives the chat commands their answers for free. The final AI-secretary step then becomes an LLM choosing among well-defined queries, instead of one writing SQL.
**Tradeoffs:** A web page makes the data reachable from a URL, so it needs authentication (decided separately). Exercise groups need new data: the `exercises` table has no group column. "PR" and "improvement" need exact definitions (a run's 5k PR is not derivable from a 10k run, for example). The page runs on the free Render service, so charts load after a cold start.
**Revisit when:** the dashboard exists and I see which numbers I actually look at, or when the chat commands start to need stats the page never showed.
