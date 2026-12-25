"""Dashboard login: one-time links and signed session cookies (DECISIONS 020).

The bot sends a link holding a random single-use token. Opening it trades the token
for a signed cookie. The database holds only a hash of each token, so a copy of the
table cannot be used to log in, and a token can be spent exactly once.
"""

import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta

import psycopg
from itsdangerous import BadSignature, URLSafeTimedSerializer

logger = logging.getLogger(__name__)

LOGIN_TOKEN_TTL = timedelta(minutes=5)
SESSION_TTL = timedelta(days=30)
SESSION_COOKIE = "tally_session"
MIN_SECRET_LENGTH = 32
_SESSION_SALT = (
    "tally-dashboard-session"  # keeps these signatures from being valid elsewhere
)
_MAX_TOKEN_LENGTH = 200  # a real token is 43 characters; refuse to hash megabytes


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- one-time login tokens ---


def create_login_token(conn: psycopg.Connection, user_id: int, now: datetime) -> str:
    """A fresh single-use token for `user_id`, valid for LOGIN_TOKEN_TTL. The raw
    token is returned once; only its hash is stored."""
    token = secrets.token_urlsafe(32)  # 256 bits of randomness
    with conn.transaction():
        # Housekeeping: this user's tokens that expired more than a day ago.
        conn.execute(
            "DELETE FROM login_tokens WHERE user_id = %s AND expires_at < %s",
            (user_id, now - timedelta(days=1)),
        )
        conn.execute(
            """
            INSERT INTO login_tokens (user_id, token_hash, expires_at)
            VALUES (%s, %s, %s)
            """,
            (user_id, _hash(token), now + LOGIN_TOKEN_TTL),
        )
    return token


def consume_login_token(
    conn: psycopg.Connection, token: str, now: datetime
) -> int | None:
    """Spend a token and return its user id, or None if it is unknown, already used,
    or expired. One UPDATE does the check and the spend together, so two requests
    racing for the same token cannot both succeed. A token is invalid at the instant
    it expires, not after it."""
    if not token or len(token) > _MAX_TOKEN_LENGTH:
        return None
    row = conn.execute(
        """
        UPDATE login_tokens SET used_at = %s
        WHERE token_hash = %s AND used_at IS NULL AND expires_at > %s
        RETURNING user_id
        """,
        (now, _hash(token), now),
    ).fetchone()
    return row["user_id"] if row else None


# --- signed session cookies ---


def session_secret() -> str | None:
    """The cookie-signing secret, or None if login should be off. Missing or short
    means no login at all, rather than a weak one."""
    secret = os.environ.get("SESSION_SECRET", "")
    if len(secret) < MIN_SECRET_LENGTH:
        return None
    return secret


def _serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt=_SESSION_SALT)


def sign_session(user_id: int, secret: str) -> str:
    return _serializer(secret).dumps({"uid": user_id})


def read_session(
    cookie: str | None, secret: str, max_age_s: float = SESSION_TTL.total_seconds()
) -> int | None:
    """The user id in a session cookie, or None if it is missing, malformed, signed
    with another secret, tampered with, or older than `max_age_s`."""
    if not cookie:
        return None
    try:
        data = _serializer(secret).loads(cookie, max_age=max_age_s)
    except BadSignature:  # SignatureExpired and BadTimeSignature are subclasses
        return None
    user_id = data.get("uid") if isinstance(data, dict) else None
    # bool is an int subclass; a cookie holding True must not log in as user 1.
    if isinstance(user_id, bool) or not isinstance(user_id, int):
        return None
    return user_id
