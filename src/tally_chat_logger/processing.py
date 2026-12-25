"""Background work after a message is stored: parse it and record the outcome."""

import logging

import psycopg
from psycopg.types.json import Jsonb

from tally_chat_logger.db import connect
from tally_chat_logger.llm import ParseError, ParseUnavailable, parse_workout
from tally_chat_logger.parsing import ParsedWorkout, to_run_values
from tally_chat_logger.replies import UNAVAILABLE_TEXT, reply_for_parse
from tally_chat_logger.telegram import TelegramSendError, send_message

logger = logging.getLogger(__name__)


def process_message(conn: psycopg.Connection, raw_message_id: int) -> None:
    """Parse one pending raw message and store the result on its row.

    Expects an autocommit connection so no transaction is open during the LLM
    call. Only a row still 'pending' is touched, so a duplicate run is harmless.
    """
    row = conn.execute(
        """
        SELECT text, external_id FROM raw_messages
        WHERE id = %s AND parse_status = 'pending'
        """,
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
    except ParseUnavailable as exc:
        # Our side is broken, not the message: leave the row 'pending' so it can be
        # retried, and say so instead of blaming the wording.
        logger.error("parser unavailable for raw_message %s: %s", raw_message_id, exc)
        _tell(row["external_id"], raw_message_id, UNAVAILABLE_TEXT, None)
        return
    except ParseError as exc:
        logger.error("parse failed for raw_message %s: %s", raw_message_id, exc)
        workout = None

    if workout is not None:
        workout = _clean_exercises(workout, known)
    if workout is not None and workout.kind == "run":
        try:
            to_run_values(workout.run)  # the same conversion Confirm will use
        except ValueError as exc:
            # Readable but not storable (say, a distance that rounds to zero): fail it
            # now, not as a Confirm button that can never work.
            logger.error("unusable run for raw_message %s: %s", raw_message_id, exc)
            workout = None

    status = "failed" if workout is None else "parsed"
    # mode="json" turns Decimal into a string, which model_validate reads back.
    result = None if workout is None else workout.model_dump(mode="json")
    if _finish(conn, raw_message_id, status, result):
        _notify(row["external_id"], raw_message_id, workout)


def _clean_exercises(workout: ParsedWorkout, known: list[str]) -> ParsedWorkout:
    """Structured output fixes the shape, not the values, so check every name the
    model returned against the known list. A name that isn't known is unresolved;
    candidates keep only known names, deduplicated; fewer than two left means it
    isn't ambiguous, so it takes the new-exercise path instead of failing later."""
    cleaned = []
    for e in workout.exercises:
        if e.name in known:
            # Resolved: nothing else about it matters.
            update = {"candidates": [], "suggested_name": None}
        else:
            candidates = list(dict.fromkeys(c for c in e.candidates if c in known))
            update = {
                "name": None,
                "candidates": candidates if len(candidates) >= 2 else [],
            }
        cleaned.append(e.model_copy(update=update))
    return workout.model_copy(update={"exercises": cleaned})


def _finish(
    conn: psycopg.Connection, raw_message_id: int, status: str, result: dict | None
) -> bool:
    """Write the outcome; True if this run won the 'pending' guard."""
    # The status guard repeats here: another run may have finished while we
    # waited on the model, and its result should win.
    with conn.transaction():
        cur = conn.execute(
            """
            UPDATE raw_messages
            SET parse_status = %s, parse_result = %s
            WHERE id = %s AND parse_status = 'pending'
            """,
            (status, None if result is None else Jsonb(result), raw_message_id),
        )
        return cur.rowcount == 1


def _notify(
    external_id: str, raw_message_id: int, workout: ParsedWorkout | None
) -> None:
    """Tell the user how the parse went."""
    text, keyboard = reply_for_parse(raw_message_id, workout)
    _tell(external_id, raw_message_id, text, keyboard)


def _tell(
    external_id: str, raw_message_id: int, text: str, keyboard: dict | None
) -> None:
    """Send a bot message. A failed send is logged, not raised: the outcome is
    already stored, and the user just sees no reply or no buttons."""
    chat_id = int(external_id.split(":")[0])  # "{chat_id}:{message_id}", see 009
    try:
        send_message(chat_id, text, reply_markup=keyboard)
    except TelegramSendError:
        logger.exception("parse reply failed for raw_message %s", raw_message_id)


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
