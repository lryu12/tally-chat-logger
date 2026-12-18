import hmac
import logging
import os
import re
from collections.abc import Iterator
from typing import Annotated, Any

import psycopg
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from tally_chat_logger.confirm import (
    add_exercises,
    cancel_workout,
    confirm_workout,
    pick_exercise,
)
from tally_chat_logger.db import connect
from tally_chat_logger.processing import parse_in_background
from tally_chat_logger.replies import (
    ALREADY_HANDLED_TEXT,
    CANCELLED_TEXT,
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

app = FastAPI()


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(
    request: Request, exc: psycopg.OperationalError
) -> JSONResponse:
    """Any route or dependency that can't reach Postgres becomes a 503."""
    logger.error("database unavailable on %s", request.url.path, exc_info=exc)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


def get_conn() -> Iterator[psycopg.Connection]:
    """Request-scoped connection: opened before the route, closed after it.

    Autocommit, so every `with conn.transaction():` is the outermost block and
    really commits. Without it, any statement run earlier (a lookup, say) opens a
    transaction implicitly, the block becomes a savepoint, and close() rolls the
    whole thing back: the bot said "Logged" and nothing was saved.
    """
    conn = connect()
    conn.autocommit = True
    try:
        yield conn
    finally:
        conn.close()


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


def _allowed_user_ids() -> set[int]:
    """Parse TELEGRAM_ALLOWED_USER_IDS ("123,456") into a set of ints."""
    raw = os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "")
    return {int(part) for part in raw.split(",") if part.strip()}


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
    if sender_id not in _allowed_user_ids() or match is None:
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


@app.post("/telegram/webhook")
def telegram_webhook(
    update: dict[str, Any],
    background_tasks: BackgroundTasks,
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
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
    if sender_id not in _allowed_user_ids() or not text:
        return {"ok": True}

    chat_id = message["chat"]["id"]
    message_id = message["message_id"]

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
            INSERT INTO raw_messages (user_id, channel, external_id, text)
            VALUES (%s, 'telegram', %s, %s)
            ON CONFLICT (channel, external_id)
                DO UPDATE SET external_id = EXCLUDED.external_id
            RETURNING id, parse_status
            """,
            (user["id"], f"{chat_id}:{message_id}", text),
        ).fetchone()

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
