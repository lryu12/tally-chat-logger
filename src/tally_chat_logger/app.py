import hmac
import logging
import os
import re
from datetime import datetime
from typing import Annotated, Any

import psycopg
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from tally_chat_logger.api import router as api_router
from tally_chat_logger.auth import create_login_token, session_secret
from tally_chat_logger.confirm import (
    add_exercises,
    cancel_workout,
    confirm_workout,
    pick_exercise,
)
from tally_chat_logger.dashboard import router as dashboard_router
from tally_chat_logger.deps import allowed_user_ids, get_conn, get_now
from tally_chat_logger.frontend import router as frontend_router
from tally_chat_logger.processing import parse_in_background
from tally_chat_logger.replies import (
    ALREADY_HANDLED_TEXT,
    CANCELLED_TEXT,
    DASHBOARD_LINK_TEXT,
    DASHBOARD_UNAVAILABLE_TEXT,
    SAVE_FAILED_TEXT,
    confirmed_text,
    reply_for_parse,
)
from tally_chat_logger.telegram import (
    TelegramSendError,
    answer_callback_query,
    edit_message_text,
    send_message,
)

logger = logging.getLogger(__name__)

# No public docs or schema: this API serves one person's training data, and the login
# is the only way in.
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(dashboard_router)
app.include_router(api_router)


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(
    request: Request, exc: psycopg.OperationalError
) -> JSONResponse:
    """Any route or dependency that can't reach Postgres becomes a 503."""
    logger.error("database unavailable on %s", request.url.path, exc_info=exc)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.get("/health")
def health(conn: Annotated[psycopg.Connection, Depends(get_conn)]) -> dict[str, str]:
    try:
        conn.execute("SELECT 1")
        return {"status": "ok"}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Server is down")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness: the process is up. Deliberately no database access, so platform
    health checks polling this route don't keep the database awake."""
    return {"status": "ok"}


CALLBACK_DATA = re.compile(
    r"(?P<action>confirm|cancel|add|pick):(?P<id>\d+)(?::(?P<exercise>\d+):(?P<candidate>\d+))?"
)


def _handle_callback(
    conn: psycopg.Connection, callback: dict[str, Any]
) -> dict[str, bool]:
    """A tap on an Add/Pick/Confirm/Cancel button. The secret was checked by the
    caller; here the tapper must be allowlisted and own the row, and the button data
    is only a row id and indexes into it, never workout data or names."""
    sender_id = callback.get("from", {}).get("id")
    match = CALLBACK_DATA.fullmatch(callback.get("data") or "")
    if sender_id not in allowed_user_ids() or match is None:
        return {"ok": True}
    # Only a pick carries indexes; any other shape is not one of our buttons.
    if (match["action"] == "pick") != (match["exercise"] is not None):
        return {"ok": True}
    user = conn.execute(
        "SELECT id FROM users WHERE telegram_id = %s", (sender_id,)
    ).fetchone()
    if user is None:
        return {"ok": True}

    action, raw_message_id = match["action"], int(match["id"])
    edit_text: str | None
    edit_markup: dict | None = None
    try:
        if action == "confirm":
            workout = confirm_workout(conn, user["id"], raw_message_id)
            toast = "Logged" if workout else ALREADY_HANDLED_TEXT
            edit_text = confirmed_text(workout) if workout else ALREADY_HANDLED_TEXT
        elif action in ("add", "pick"):
            if action == "add":
                workout = add_exercises(conn, user["id"], raw_message_id)
                toast = "Added"
            else:
                workout = pick_exercise(
                    conn,
                    user["id"],
                    raw_message_id,
                    int(match["exercise"]),
                    int(match["candidate"]),
                )
                toast = "Picked"
            if workout:
                # The message moves to its next step: another pick, an add, or Confirm.
                edit_text, edit_markup = reply_for_parse(raw_message_id, workout)
            else:
                toast = edit_text = ALREADY_HANDLED_TEXT
        else:
            done = cancel_workout(conn, user["id"], raw_message_id)
            toast = CANCELLED_TEXT if done else ALREADY_HANDLED_TEXT
            edit_text = toast
    except ValueError:
        # The transaction rolled back; the row is still 'parsed' and the buttons stay.
        logger.exception("confirm failed for raw_message %s", raw_message_id)
        toast, edit_text = SAVE_FAILED_TEXT, None

    # After the commit, like the "Saved" reply (010): a 502 makes Telegram redeliver
    # the tap, which then finds the row already handled and still fixes the message.
    message = callback.get("message") or {}
    try:
        answer_callback_query(callback["id"], toast)
        if edit_text is not None and "message_id" in message:
            edit_message_text(
                message["chat"]["id"], message["message_id"], edit_text, edit_markup
            )
    except TelegramSendError as exc:
        logger.error("callback reply failed for %s", raw_message_id, exc_info=exc)
        raise HTTPException(status_code=502, detail="Reply failed")
    return {"ok": True}


def _command(text: str) -> str | None:
    """The bot command a message starts with, lowercased and without the bot's name
    ("/Dashboard@tallybot now" is "/dashboard"), or None for ordinary text."""
    if not text.startswith("/"):
        return None
    return text.split()[0].split("@")[0].lower()


def _send_dashboard_link(
    conn: psycopg.Connection, user_id: int, chat_id: int, now: datetime
) -> None:
    """Reply with a one-time login link. Never logged: the URL holds the token. Like
    the "Saved" reply, it runs on every delivery, so a retry after a failed send gets
    a fresh link (older unused ones simply expire)."""
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    if not base or session_secret() is None:
        logger.error(
            "dashboard link asked for, but PUBLIC_BASE_URL or SESSION_SECRET is unset"
        )
        text = DASHBOARD_UNAVAILABLE_TEXT
    else:
        token = create_login_token(conn, user_id, now)
        text = DASHBOARD_LINK_TEXT.format(url=f"{base}/auth/login?token={token}")
    try:
        send_message(chat_id, text, disable_link_preview=True)
    except TelegramSendError as exc:
        logger.error("dashboard reply to %s failed", chat_id, exc_info=exc)
        raise HTTPException(status_code=502, detail="Reply failed")


@app.post("/telegram/webhook")
def telegram_webhook(
    update: dict[str, Any],
    background_tasks: BackgroundTasks,
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    now: Annotated[datetime, Depends(get_now)],
    x_telegram_bot_api_secret_token: Annotated[str | None, Header()] = None,
) -> dict[str, bool]:
    # Fail closed: an unset secret or a missing/wrong header is the same 401.
    # Compare as bytes: compare_digest raises TypeError on non-ASCII str.
    expected = os.environ.get("TELEGRAM_WEBHOOK_SECRET")
    if (
        not expected
        or not x_telegram_bot_api_secret_token
        or not hmac.compare_digest(
            expected.encode(), x_telegram_bot_api_secret_token.encode()
        )
    ):
        raise HTTPException(status_code=401, detail="Unauthorized")

    # Everything below returns 200 when it ignores an update: Telegram retries
    # on non-2xx, and we don't want it resending something we'll never store.
    if "callback_query" in update:
        return _handle_callback(conn, update["callback_query"])

    message = update.get("message")
    if message is None:
        return {"ok": True}

    sender_id = message.get("from", {}).get("id")
    text = message.get("text")
    if sender_id not in allowed_user_ids() or not text:
        return {"ok": True}

    chat_id = message["chat"]["id"]
    message_id = message["message_id"]
    command = _command(text)
    # /dashboard is a request to the bot, not a workout: store it for the record, but
    # as 'ignored' so nothing tries to parse it.
    status = "ignored" if command == "/dashboard" else "pending"

    with conn.transaction():
        # DO UPDATE (a no-op) so RETURNING yields the id on the conflict path too.
        user = conn.execute(
            """
            INSERT INTO users (telegram_id)
            VALUES (%s)
            ON CONFLICT (telegram_id) DO UPDATE SET telegram_id = EXCLUDED.telegram_id
            RETURNING id
            """,
            (sender_id,),
        ).fetchone()

        # Same no-op DO UPDATE trick as above, so a redelivery also gets its row.
        stored = conn.execute(
            """
            INSERT INTO raw_messages (user_id, channel, external_id, text, parse_status)
            VALUES (%s, 'telegram', %s, %s, %s)
            ON CONFLICT (channel, external_id)
                DO UPDATE SET external_id = EXCLUDED.external_id
            RETURNING id, parse_status
            """,
            (user["id"], f"{chat_id}:{message_id}", text, status),
        ).fetchone()

    if command == "/dashboard":
        _send_dashboard_link(conn, user["id"], chat_id, now)
        return {"ok": True}

    # After the commit, so we never say "Saved" for something that isn't. Runs on
    # every delivery, duplicates included, so a retry re-attempts a failed reply.
    try:
        send_message(chat_id, "Saved")
    except TelegramSendError as exc:
        logger.error("reply to %s:%s failed", chat_id, message_id, exc_info=exc)
        raise HTTPException(status_code=502, detail="Reply failed")

    # After the reply: a 502 above skips this, and Telegram's redelivery (a
    # duplicate, still 'pending') schedules the parse instead.
    if stored["parse_status"] == "pending":
        background_tasks.add_task(parse_in_background, stored["id"])

    return {"ok": True}


# Last on purpose: its catch-all path matches anything, and routes match in the order
# they were registered, so every real route above has to come first.
app.include_router(frontend_router)
