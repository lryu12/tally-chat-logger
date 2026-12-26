"""Dependencies and helpers shared by the routes."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime

import psycopg

from tally_chat_logger.db import connect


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


def get_now() -> datetime:
    """The current moment. A dependency so tests can set the clock."""
    return datetime.now(UTC)


def allowed_user_ids() -> set[int]:
    """Parse TELEGRAM_ALLOWED_USER_IDS ("123,456") into a set of ints. The one
    authority on who may use the bot and, through it, the dashboard."""
    raw = os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "")
    return {int(part) for part in raw.split(",") if part.strip()}
