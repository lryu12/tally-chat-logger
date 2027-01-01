import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from itsdangerous import URLSafeTimedSerializer

from tally_chat_logger import app as app_module
from tally_chat_logger.app import app
from tally_chat_logger.auth import (
    LOGIN_TOKEN_TTL,
    SESSION_COOKIE,
    create_login_token,
    read_session,
    sign_session,
)
from tally_chat_logger.deps import get_conn, get_now

BASE = "https://tally.example.test"
SECRET = "s" * 40
WEBHOOK_SECRET = "webhook-secret"
SENDER = 424242
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", str(SENDER))
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    monkeypatch.setenv("SESSION_SECRET", SECRET)


@pytest.fixture
def sent(monkeypatch):
    """Bot messages instead of Telegram calls."""
    messages = []

    def fake_send(chat_id, text, reply_markup=None, disable_link_preview=False):
        messages.append(
            SimpleNamespace(chat_id=chat_id, text=text, no_preview=disable_link_preview)
        )

    monkeypatch.setattr(app_module, "send_message", fake_send)
    return messages


@pytest.fixture
def parses(monkeypatch):
    scheduled = []
    monkeypatch.setattr(app_module, "parse_in_background", scheduled.append)
    return scheduled


@pytest.fixture
def clock():
    return {"now": NOW}


@pytest.fixture
def client(conn, clock, sent, parses):
    conn.execute("SELECT 1")  # open the test transaction first, as the webhook tests do

    def test_conn():
        yield conn

    app.dependency_overrides[get_conn] = test_conn
    app.dependency_overrides[get_now] = lambda: clock["now"]
    # https base URL, so the Secure cookie is sent back like a browser would.
    yield TestClient(app, base_url=BASE)
    app.dependency_overrides.clear()


def make_user(conn, telegram_id=SENDER):
    return conn.execute(
        """
        INSERT INTO users (telegram_id) VALUES (%s)
        ON CONFLICT (telegram_id) DO UPDATE SET telegram_id = EXCLUDED.telegram_id
        RETURNING id
        """,
        (telegram_id,),
    ).fetchone()["id"]


def say(client, text, sender=SENDER, message_id=7):
    update = {
        "update_id": 1,
        "message": {
            "message_id": message_id,
            "from": {"id": sender},
            "chat": {"id": sender},
            "text": text,
        },
    }
    return client.post(
        "/telegram/webhook",
        json=update,
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
    )


def token_in(message):
    return message.text.split("token=")[1].strip()


def log_in(client, conn, telegram_id=SENDER):
    """Log a user in the way a person would: token, then the button."""
    user_id = make_user(conn, telegram_id)
    token = create_login_token(conn, user_id, NOW)
    response = client.post(f"/auth/login?token={token}", follow_redirects=False)
    assert response.status_code == 303
    return user_id, token


# --- the /dashboard command ---


def test_dashboard_command_sends_a_one_time_link_without_saying_saved(
    client, conn, sent
):
    response = say(client, "/dashboard")

    assert response.status_code == 200
    [message] = sent
    assert message.chat_id == SENDER
    assert message.text.startswith("Your dashboard link")
    assert f"{BASE}/auth/login?token=" in message.text
    assert message.no_preview is True  # a preview fetch must not use up the token
    assert "Saved" not in message.text


def test_the_link_holds_a_working_token_for_the_sender(client, conn, sent):
    say(client, "/dashboard")

    token = token_in(sent[0])
    response = client.post(f"/auth/login?token={token}", follow_redirects=False)

    assert response.status_code == 303
    cookie = response.cookies[SESSION_COOKIE]
    user_id = conn.execute(
        "SELECT id FROM users WHERE telegram_id = %s", (SENDER,)
    ).fetchone()["id"]
    assert read_session(cookie, SECRET) == user_id


def test_the_command_is_stored_as_ignored_and_never_parsed(client, conn, parses):
    say(client, "/dashboard")

    row = conn.execute(
        "SELECT text, parse_status FROM raw_messages WHERE external_id = %s",
        (f"{SENDER}:7",),
    ).fetchone()
    assert (row["text"], row["parse_status"]) == ("/dashboard", "ignored")
    assert parses == []


@pytest.mark.parametrize(
    "text",
    [
        "/dashboard",
        "/Dashboard",
        "/DASHBOARD",
        "/dashboard@tallybot",
        "/dashboard please",
    ],
)
def test_the_command_is_recognised_in_its_usual_spellings(client, sent, text):
    say(client, text)

    assert sent[0].text.startswith("Your dashboard link")


@pytest.mark.parametrize(
    "text", ["/dashboards", "dashboard", "show /dashboard", "/dash"]
)
def test_other_text_is_not_the_command(client, sent, text):
    say(client, text)

    assert sent[0].text != "" and "dashboard link" not in sent[0].text


def test_a_sender_who_is_not_allowlisted_gets_nothing(client, conn, sent):
    response = say(client, "/dashboard", sender=999)

    assert response.status_code == 200
    assert sent == []
    assert conn.execute("SELECT count(*) AS n FROM login_tokens").fetchone()["n"] == 0


@pytest.mark.parametrize("missing", ["PUBLIC_BASE_URL", "SESSION_SECRET"])
def test_without_the_dashboard_settings_the_bot_says_so_and_makes_no_token(
    client, conn, sent, monkeypatch, missing
):
    monkeypatch.delenv(missing)

    say(client, "/dashboard")

    assert "isn't set up" in sent[0].text
    assert "token" not in sent[0].text
    assert conn.execute("SELECT count(*) AS n FROM login_tokens").fetchone()["n"] == 0


def test_a_failed_send_returns_502_and_the_retry_gets_a_fresh_link(
    client, conn, sent, monkeypatch
):
    attempts = []

    def flaky(chat_id, text, reply_markup=None, disable_link_preview=False):
        attempts.append(text)
        if len(attempts) == 1:
            raise app_module.TelegramSendError("Telegram returned 500")
        sent.append(SimpleNamespace(chat_id=chat_id, text=text))

    monkeypatch.setattr(app_module, "send_message", flaky)

    first = say(client, "/dashboard")
    retry = say(client, "/dashboard")  # Telegram redelivering after the 502

    assert (first.status_code, retry.status_code) == (502, 200)
    assert token_in(sent[0]) != token_in(SimpleNamespace(text=attempts[0]))


def test_the_token_never_reaches_the_logs(client, sent, monkeypatch, caplog):
    def down(chat_id, text, reply_markup=None, disable_link_preview=False):
        attempts.append(text)
        raise app_module.TelegramSendError("Telegram returned 500")

    attempts = []
    monkeypatch.setattr(app_module, "send_message", down)

    with caplog.at_level(logging.DEBUG):
        say(client, "/dashboard")

    token = token_in(SimpleNamespace(text=attempts[0]))
    assert token not in caplog.text


# --- the login page and button ---


def test_opening_the_link_only_shows_a_button(client):
    response = client.get("/auth/login?token=abc123")

    assert response.status_code == 200
    assert 'action="/auth/login?token=abc123"' in response.text
    assert "<button>Continue</button>" in response.text
    assert SESSION_COOKIE not in response.cookies
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_a_link_preview_fetching_the_page_does_not_use_up_the_token(client, conn):
    user_id = make_user(conn)
    token = create_login_token(conn, user_id, NOW)

    for _ in range(3):  # Telegram, a mail scanner, a browser prefetch
        assert client.get(f"/auth/login?token={token}").status_code == 200

    response = client.post(f"/auth/login?token={token}", follow_redirects=False)
    assert response.status_code == 303


def test_a_token_with_markup_in_it_is_escaped_on_the_page(client):
    response = client.get('/auth/login?token="><script>alert(1)</script>')

    assert "<script>" not in response.text
    assert (
        "%3Cscript%3E" in response.text
    )  # carried as data in the URL, never as markup


def test_the_page_says_so_when_login_is_not_configured(client, monkeypatch):
    monkeypatch.delenv("SESSION_SECRET")

    assert client.get("/auth/login?token=x").status_code == 503
    assert client.post("/auth/login?token=x").status_code == 503


def test_pressing_the_button_sets_a_locked_down_cookie_and_goes_home(client, conn):
    user_id = make_user(conn)
    token = create_login_token(conn, user_id, NOW)

    response = client.post(f"/auth/login?token={token}", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"].lower()
    assert f"{SESSION_COOKIE}=" in cookie
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert "max-age=2592000" in cookie  # 30 days
    assert response.headers["referrer-policy"] == "no-referrer"
    assert read_session(response.cookies[SESSION_COOKIE], SECRET) == user_id


def test_the_cookie_is_not_marked_secure_for_a_plain_http_dashboard(
    client, conn, monkeypatch
):
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://localhost:8000")
    token = create_login_token(conn, make_user(conn), NOW)

    response = client.post(f"/auth/login?token={token}", follow_redirects=False)

    assert "secure" not in response.headers["set-cookie"].lower()


def test_a_used_link_cannot_log_in_again(client, conn):
    _, token = log_in(client, conn)
    fresh = TestClient(app, base_url=BASE)  # a second browser with the same link

    response = fresh.post(f"/auth/login?token={token}", follow_redirects=False)

    assert response.status_code == 400
    assert "set-cookie" not in response.headers


def test_an_expired_link_unknown_token_and_empty_token_all_fail_the_same_way(
    client, conn, clock
):
    token = create_login_token(conn, make_user(conn), NOW)
    clock["now"] = NOW + LOGIN_TOKEN_TTL

    expired = client.post(f"/auth/login?token={token}")
    unknown = client.post("/auth/login?token=not-a-real-token")
    empty = client.post("/auth/login")

    assert expired.status_code == unknown.status_code == empty.status_code == 400
    assert expired.text == unknown.text == empty.text  # nothing says which it was
    assert SESSION_COOKIE not in expired.cookies


# --- the session ---


def test_the_api_needs_a_login(client):
    assert client.get("/api/me").status_code == 401


def test_a_logged_in_browser_can_use_the_api(client, conn):
    user_id, _ = log_in(client, conn)

    response = client.get("/api/me")

    assert response.status_code == 200
    assert response.json() == {
        "id": user_id,
        "timezone": "America/Vancouver",
        "goals": {"runs": 4, "lifts": 3, "distance_km": 40},
    }


def test_the_users_own_timezone_is_used(client, conn):
    user_id, _ = log_in(client, conn)
    conn.execute("UPDATE users SET timezone = 'Asia/Seoul' WHERE id = %s", (user_id,))

    assert client.get("/api/me").json()["timezone"] == "Asia/Seoul"


def test_an_unknown_timezone_falls_back_to_the_home_zone(client, conn):
    user_id, _ = log_in(client, conn)
    conn.execute("UPDATE users SET timezone = 'Mars/Base' WHERE id = %s", (user_id,))

    assert client.get("/api/me").json()["timezone"] == "America/Vancouver"


def test_a_tampered_cookie_is_refused(client, conn):
    log_in(client, conn)
    cookie = client.cookies[SESSION_COOKIE]
    client.cookies.set(SESSION_COOKIE, cookie[:-2] + "xx", domain="tally.example.test")

    assert client.get("/api/me").status_code == 401


def test_a_cookie_signed_with_another_secret_is_refused(client, conn):
    user_id = make_user(conn)
    forged = sign_session(user_id, "x" * 40)
    client.cookies.set(SESSION_COOKIE, forged, domain="tally.example.test")

    assert client.get("/api/me").status_code == 401


def test_a_cookie_for_a_user_that_does_not_exist_is_refused(client):
    client.cookies.set(
        SESSION_COOKIE, sign_session(999_999_999, SECRET), domain="tally.example.test"
    )

    assert client.get("/api/me").status_code == 401


def test_a_cookie_survives_nothing_once_the_secret_changes(client, conn, monkeypatch):
    log_in(client, conn)
    monkeypatch.setenv("SESSION_SECRET", "r" * 40)  # rotated

    assert client.get("/api/me").status_code == 401


def test_removing_someone_from_the_allowlist_ends_their_access_at_once(
    client, conn, monkeypatch
):
    log_in(client, conn)
    assert client.get("/api/me").status_code == 200

    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "999")

    assert client.get("/api/me").status_code == 401


def test_a_validly_signed_cookie_with_the_wrong_payload_is_refused(client, conn):
    make_user(conn)
    odd = URLSafeTimedSerializer(SECRET, salt="tally-dashboard-session").dumps(
        {"uid": "1"}
    )
    client.cookies.set(SESSION_COOKIE, odd, domain="tally.example.test")

    assert client.get("/api/me").status_code == 401


def test_logging_out_clears_the_cookie(client, conn):
    log_in(client, conn)
    assert client.get("/api/me").status_code == 200

    response = client.post("/auth/logout")

    assert response.status_code == 204
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert client.get("/api/me").status_code == 401


def test_the_home_page_tells_a_visitor_how_to_get_in(client):
    assert "Send /dashboard" in client.get("/").text


def test_the_home_page_never_touches_the_database(client):
    # The page is static. If / opened a connection it would fail, and slow, whenever
    # the database is down or still waking up.
    def no_database():
        raise AssertionError("the home page must not connect to the database")
        yield  # pragma: no cover

    app.dependency_overrides[get_conn] = no_database

    assert client.get("/").status_code == 200


def test_a_logged_in_session_lasts_thirty_days_not_longer():
    cookie = sign_session(5, SECRET)

    assert read_session(cookie, SECRET) == 5
    assert (
        read_session(cookie, SECRET, max_age_s=timedelta(days=30).total_seconds()) == 5
    )
    assert read_session(cookie, SECRET, max_age_s=-1) is None
