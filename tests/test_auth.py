import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from itsdangerous import URLSafeTimedSerializer

from tally_chat_logger.auth import (
    LOGIN_TOKEN_TTL,
    consume_login_token,
    create_login_token,
    read_session,
    session_secret,
    sign_session,
)

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
SECRET = "s" * 40


@pytest.fixture
def other_user_id(conn):
    return conn.execute(
        "INSERT INTO users (telegram_id) VALUES (%s) RETURNING id", (555222,)
    ).fetchone()["id"]


# --- login tokens ---


def test_a_token_is_long_random_and_never_stored_raw(conn, user_id):
    token = create_login_token(conn, user_id, NOW)

    assert len(token) >= 40
    row = conn.execute(
        "SELECT token_hash, expires_at, used_at FROM login_tokens WHERE user_id = %s",
        (user_id,),
    ).fetchone()
    assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    assert token not in row["token_hash"]
    assert row["expires_at"] == NOW + LOGIN_TOKEN_TTL
    assert row["used_at"] is None


def test_every_token_is_different(conn, user_id):
    tokens = {create_login_token(conn, user_id, NOW) for _ in range(50)}

    assert len(tokens) == 50


def test_a_token_logs_its_user_in_once(conn, user_id):
    token = create_login_token(conn, user_id, NOW)

    assert consume_login_token(conn, token, NOW + timedelta(seconds=30)) == user_id
    assert consume_login_token(conn, token, NOW + timedelta(seconds=31)) is None


def test_a_spent_token_is_marked_used(conn, user_id):
    token = create_login_token(conn, user_id, NOW)
    at = NOW + timedelta(seconds=30)

    consume_login_token(conn, token, at)

    used = conn.execute(
        "SELECT used_at FROM login_tokens WHERE user_id = %s", (user_id,)
    ).fetchone()["used_at"]
    assert used == at


def test_a_token_is_valid_until_the_instant_it_expires(conn, user_id):
    token = create_login_token(conn, user_id, NOW)
    expiry = NOW + LOGIN_TOKEN_TTL

    assert consume_login_token(conn, token, expiry - timedelta(seconds=1)) == user_id


def test_a_token_is_dead_at_the_instant_it_expires(conn, user_id):
    token = create_login_token(conn, user_id, NOW)

    assert consume_login_token(conn, token, NOW + LOGIN_TOKEN_TTL) is None
    # And a failed attempt does not spend it for later either way.
    used = conn.execute(
        "SELECT used_at FROM login_tokens WHERE user_id = %s", (user_id,)
    ).fetchone()["used_at"]
    assert used is None


@pytest.mark.parametrize("bad", ["", "nope", "a" * 43, "a" * 500, " ", "' OR 1=1 --"])
def test_unknown_or_malformed_tokens_log_nobody_in(conn, user_id, bad):
    create_login_token(conn, user_id, NOW)

    assert consume_login_token(conn, bad, NOW) is None


def test_a_token_belongs_to_the_user_it_was_made_for(conn, user_id, other_user_id):
    mine = create_login_token(conn, user_id, NOW)
    theirs = create_login_token(conn, other_user_id, NOW)

    assert consume_login_token(conn, theirs, NOW) == other_user_id
    assert consume_login_token(conn, mine, NOW) == user_id


def test_spending_one_token_leaves_the_users_other_tokens_valid(conn, user_id):
    first = create_login_token(conn, user_id, NOW)
    second = create_login_token(conn, user_id, NOW)

    consume_login_token(conn, first, NOW)

    assert consume_login_token(conn, second, NOW) == user_id


def test_old_expired_tokens_are_cleaned_up_for_that_user_only(
    conn, user_id, other_user_id
):
    old = NOW - timedelta(days=3)
    create_login_token(conn, user_id, old)
    create_login_token(conn, other_user_id, old)

    create_login_token(conn, user_id, NOW)  # creating a new one triggers the cleanup

    counts = {
        row["user_id"]: row["n"]
        for row in conn.execute(
            "SELECT user_id, count(*) AS n FROM login_tokens GROUP BY user_id"
        )
    }
    assert counts[user_id] == 1  # the 3-day-old one is gone, the new one stays
    assert counts[other_user_id] == 1  # untouched


def test_deleting_a_user_deletes_their_tokens(conn, other_user_id):
    create_login_token(conn, other_user_id, NOW)

    conn.execute("DELETE FROM users WHERE id = %s", (other_user_id,))

    left = conn.execute(
        "SELECT count(*) AS n FROM login_tokens WHERE user_id = %s", (other_user_id,)
    ).fetchone()["n"]
    assert left == 0


# --- session cookies ---


def test_a_session_round_trips():
    assert read_session(sign_session(42, SECRET), SECRET) == 42


def test_a_missing_or_garbage_cookie_is_no_session():
    assert read_session(None, SECRET) is None
    assert read_session("", SECRET) is None
    assert read_session("garbage", SECRET) is None
    assert read_session("a.b.c", SECRET) is None


def test_a_tampered_cookie_is_rejected():
    cookie = sign_session(42, SECRET)
    flipped = cookie[:-1] + ("A" if cookie[-1] != "A" else "B")
    _, _, signature = cookie.partition(".")

    assert read_session(flipped, SECRET) is None
    # Swapping in another user's payload with this signature must fail too.
    other_payload = sign_session(1, SECRET).partition(".")[0]
    assert read_session(f"{other_payload}.{signature}", SECRET) is None


def test_a_cookie_signed_with_another_secret_is_rejected():
    assert read_session(sign_session(42, "x" * 40), SECRET) is None


def test_a_cookie_signed_for_another_purpose_is_rejected():
    foreign = URLSafeTimedSerializer(SECRET, salt="something-else").dumps({"uid": 42})

    assert read_session(foreign, SECRET) is None


def test_an_old_session_expires():
    cookie = sign_session(42, SECRET)

    assert read_session(cookie, SECRET, max_age_s=3600) == 42
    assert read_session(cookie, SECRET, max_age_s=-1) is None  # older than the limit


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"uid": "42"},
        {"uid": None},
        {"uid": 4.5},
        {"uid": True},
        {"user": 42},
        [42],
        "42",
        42,
    ],
)
def test_a_validly_signed_but_wrong_shaped_payload_is_rejected(payload):
    cookie = URLSafeTimedSerializer(SECRET, salt="tally-dashboard-session").dumps(
        payload
    )

    assert read_session(cookie, SECRET) is None


# --- the secret ---


def test_login_is_off_without_a_long_enough_secret(monkeypatch):
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    assert session_secret() is None

    monkeypatch.setenv("SESSION_SECRET", "short")
    assert session_secret() is None

    monkeypatch.setenv("SESSION_SECRET", "x" * 31)
    assert session_secret() is None

    monkeypatch.setenv("SESSION_SECRET", "x" * 32)
    assert session_secret() == "x" * 32
