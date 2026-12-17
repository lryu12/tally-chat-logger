"""Background work after a message is stored: parse it and record the outcome."""

import logging

import psycopg
from psycopg.types.json import Jsonb

from tally_chat_logger.db import connect
from tally_chat_logger.llm import ParseError, parse_workout

logger = logging.getLogger(__name__)


def process_message(conn: psycopg.Connection, raw_message_id: int) -> None:
    """Parse one pending raw message and store the result on its row.

    Expects an autocommit connection so no transaction is open during the LLM
    call. Only a row still 'pending' is touched, so a duplicate run is harmless.
    """
    row = conn.execute(
        "SELECT text FROM raw_messages WHERE id = %s AND parse_status = 'pending'",
        (raw_message_id,),
    ).fetchone()
    if row is None:
        return  # already handled, or gone

    text = row["text"]
    if text.startswith("/"):  # bot commands (/start, ...) are not workouts
        _finish(conn, raw_message_id, "ignored", None)
        return

    known = [
        r["name"] for r in conn.execute("SELECT name FROM exercises ORDER BY name")
    ]
    try:
        workout = parse_workout(text, known)
    except ParseError as exc:
        logger.error("parse failed for raw_message %s: %s", raw_message_id, exc)
        _finish(conn, raw_message_id, "failed", None)
        return

    # mode="json" turns Decimal into a string, which model_validate reads back.
    _finish(conn, raw_message_id, "parsed", workout.model_dump(mode="json"))


def _finish(
    conn: psycopg.Connection, raw_message_id: int, status: str, result: dict | None
) -> None:
    # The status guard repeats here: another run may have finished while we
    # waited on the model, and its result should win.
    with conn.transaction():
        conn.execute(
            """
            UPDATE raw_messages
            SET parse_status = %s, parse_result = %s
            WHERE id = %s AND parse_status = 'pending'
            """,
            (status, None if result is None else Jsonb(result), raw_message_id),
        )


def parse_in_background(raw_message_id: int) -> None:
    """BackgroundTasks entry point. Owns its connection (the request's is gone by
    now) and never raises: a crash here must not take the worker thread down."""
    try:
        with connect() as conn:
            conn.autocommit = True
            process_message(conn, raw_message_id)
    except Exception:
        # The row stays 'pending', so it can be found and retried.
        logger.exception("background parse crashed for raw_message %s", raw_message_id)
