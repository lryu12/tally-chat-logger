from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tally_chat_logger import app as app_module
from tally_chat_logger.app import app, get_conn
from tally_chat_logger.parsing import ParsedExercise, ParsedSet, ParsedWorkout
from tally_chat_logger.replies import add_keyboard, confirm_keyboard
from tally_chat_logger.telegram import TelegramSendError

SECRET = "test-secret"
SENDER_ID = 424242  # differs from the user_id fixture's 787878 in conftest


@pytest.fixture(autouse=True)
def sent_replies(monkeypatch):
    """Record replies instead of calling Telegram; autouse so no test can reach it."""
    replies = []
    # Patch the name where the route looks it up: in the app module.
    monkeypatch.setattr(
        app_module,
        "send_message",
        lambda chat_id, text: replies.append((chat_id, text)),
    )
    return replies


@pytest.fixture(autouse=True)
def scheduled_parses(monkeypatch):
    """Record scheduled parses instead of running them: the real task opens its own
    connection (blind to the test's uncommitted rows) and calls the LLM."""
    scheduled = []
    monkeypatch.setattr(app_module, "parse_in_background", scheduled.append)
    return scheduled


@pytest.fixture
def webhook_client(conn, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", str(SENDER_ID))

    # Open the test's transaction now. With none open, the route's
    # conn.transaction() would be the outermost one and really commit, leaking
    # rows into the dev database past the fixture's rollback.
    conn.execute("SELECT 1")

    # Hand the route the rolled-back test connection, so we can inspect what it wrote.
    def test_conn():
        yield conn

    app.dependency_overrides[get_conn] = test_conn
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_update(*, key="message", **overrides):
    """A Telegram-shaped update; overrides replace fields of the inner message."""
    message = {
        "message_id": 42,
        "from": {"id": SENDER_ID},
        "chat": {"id": SENDER_ID},
        "text": "ran 5k, 27:40",
    }
    message.update(overrides)
    return {"update_id": 1, key: message}


def post(client, update, secret=SECRET):
    headers = {} if secret is None else {"X-Telegram-Bot-Api-Secret-Token": secret}
    return client.post("/telegram/webhook", json=update, headers=headers)


def count(conn, sql, params):
    return conn.execute(sql, params).fetchone()["n"]


def count_users(conn, telegram_id=SENDER_ID):
    return count(
        conn, "SELECT count(*) AS n FROM users WHERE telegram_id = %s", (telegram_id,)
    )


def count_messages(conn, external_id="424242:42"):
    return count(
        conn,
        "SELECT count(*) AS n FROM raw_messages WHERE external_id = %s",
        (external_id,),
    )


def test_webhook_rejects_missing_secret(webhook_client, conn):
    response = post(webhook_client, make_update(), secret=None)

    assert response.status_code == 401
    assert count_messages(conn) == 0


def test_webhook_rejects_wrong_secret(webhook_client, conn):
    response = post(webhook_client, make_update(), secret="not-the-secret")

    assert response.status_code == 401
    assert count_messages(conn) == 0


def test_webhook_rejects_everything_when_server_secret_unset(
    webhook_client, conn, monkeypatch
):
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET")

    # Even a request that "matches" an empty secret must be refused: fail closed.
    response = post(webhook_client, make_update(), secret="")

    assert response.status_code == 401
    assert count_messages(conn) == 0


def test_webhook_stores_message_from_allowed_user(webhook_client, conn):
    response = post(webhook_client, make_update())

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    row = conn.execute(
        """
        SELECT r.channel, r.text, u.telegram_id
        FROM raw_messages r JOIN users u ON u.id = r.user_id
        WHERE r.external_id = %s
        """,
        ("424242:42",),
    ).fetchone()
    assert row == {
        "channel": "telegram",
        "text": "ran 5k, 27:40",
        "telegram_id": SENDER_ID,
    }


def test_webhook_ignores_sender_not_in_allowlist(webhook_client, conn):
    update = make_update(**{"from": {"id": 999}})

    response = post(webhook_client, update)

    assert response.status_code == 200
    assert count_messages(conn) == 0
    assert count_users(conn, telegram_id=999) == 0


def test_webhook_ignores_edited_message(webhook_client, conn):
    response = post(webhook_client, make_update(key="edited_message"))

    assert response.status_code == 200
    assert count_messages(conn) == 0


def test_webhook_ignores_message_without_text(webhook_client, conn):
    update = make_update()
    del update["message"]["text"]  # e.g. a photo

    response = post(webhook_client, update)

    assert response.status_code == 200
    assert count_messages(conn) == 0


def test_webhook_duplicate_delivery_stores_one_row(webhook_client, conn):
    first = post(webhook_client, make_update())
    retry = post(webhook_client, make_update())  # Telegram resending the same update

    assert first.status_code == 200
    assert retry.status_code == 200  # a retry must succeed, or Telegram keeps retrying
    assert count_users(conn) == 1
    assert count_messages(conn) == 1


def test_webhook_reuses_existing_user_for_later_messages(webhook_client, conn):
    post(webhook_client, make_update(message_id=42))
    post(webhook_client, make_update(message_id=43))

    assert count_users(conn) == 1
    assert count_messages(conn, "424242:42") == 1
    assert count_messages(conn, "424242:43") == 1


def test_webhook_replies_saved_to_the_chat(webhook_client, sent_replies):
    post(webhook_client, make_update())

    assert sent_replies == [(SENDER_ID, "Saved")]


def test_webhook_replies_again_on_duplicate_delivery(webhook_client, sent_replies):
    post(webhook_client, make_update())
    post(webhook_client, make_update())

    assert sent_replies == [(SENDER_ID, "Saved")] * 2


def _update_without_text():
    update = make_update()
    del update["message"]["text"]
    return update


@pytest.mark.parametrize(
    "update",
    [
        pytest.param(make_update(**{"from": {"id": 999}}), id="not_allowlisted"),
        pytest.param(make_update(key="edited_message"), id="edited_message"),
        pytest.param(_update_without_text(), id="no_text"),
    ],
)
def test_webhook_sends_no_reply_for_ignored_updates(
    webhook_client, sent_replies, update
):
    post(webhook_client, update)

    assert sent_replies == []


def test_webhook_sends_no_reply_when_unauthorized(webhook_client, sent_replies):
    post(webhook_client, make_update(), secret="not-the-secret")

    assert sent_replies == []


def test_webhook_failed_reply_returns_502_and_retry_replies(
    webhook_client, conn, sent_replies, monkeypatch
):
    attempts = []

    def flaky_send(chat_id, text):
        attempts.append(chat_id)
        if len(attempts) == 1:
            raise TelegramSendError("Telegram returned 500")
        sent_replies.append((chat_id, text))

    monkeypatch.setattr(app_module, "send_message", flaky_send)

    first = post(webhook_client, make_update())
    retry = post(webhook_client, make_update())  # Telegram redelivering after the 502

    assert first.status_code == 502
    assert retry.status_code == 200
    assert sent_replies == [(SENDER_ID, "Saved")]  # only the retry's reply got out
    assert count_messages(conn) == 1  # saved once, despite the failed first reply


def raw_message_id(conn, external_id="424242:42"):
    return conn.execute(
        "SELECT id FROM raw_messages WHERE external_id = %s", (external_id,)
    ).fetchone()["id"]


def test_webhook_schedules_a_parse_for_a_new_message(
    webhook_client, conn, scheduled_parses
):
    post(webhook_client, make_update())

    assert scheduled_parses == [raw_message_id(conn)]


def test_webhook_schedules_the_parse_again_for_a_pending_duplicate(
    webhook_client, conn, scheduled_parses
):
    # The original task may have died with the process; the row is still pending.
    post(webhook_client, make_update())
    post(webhook_client, make_update())

    assert scheduled_parses == [raw_message_id(conn)] * 2


def test_webhook_does_not_schedule_a_parse_for_an_already_parsed_duplicate(
    webhook_client, conn, scheduled_parses
):
    post(webhook_client, make_update())
    conn.execute("UPDATE raw_messages SET parse_status = 'parsed'")

    post(webhook_client, make_update())

    assert len(scheduled_parses) == 1  # the first delivery only


def test_webhook_schedules_no_parse_when_the_reply_fails_until_the_retry(
    webhook_client, conn, scheduled_parses, monkeypatch
):
    attempts = []

    def flaky_send(chat_id, text):
        attempts.append(chat_id)
        if len(attempts) == 1:
            raise TelegramSendError("Telegram returned 500")

    monkeypatch.setattr(app_module, "send_message", flaky_send)

    post(webhook_client, make_update())
    assert scheduled_parses == []  # a 502 response carries no background task

    post(webhook_client, make_update())  # Telegram's redelivery
    assert scheduled_parses == [raw_message_id(conn)]


@pytest.mark.parametrize(
    "update",
    [
        pytest.param(make_update(**{"from": {"id": 999}}), id="not_allowlisted"),
        pytest.param(make_update(key="edited_message"), id="edited_message"),
        pytest.param(_update_without_text(), id="no_text"),
    ],
)
def test_webhook_schedules_no_parse_for_ignored_updates(
    webhook_client, scheduled_parses, update
):
    post(webhook_client, update)

    assert scheduled_parses == []


# --- button taps (callback_query) ---

LIFT = ParsedWorkout(
    kind="lift",
    exercises=[
        ParsedExercise(
            name="bench_press",
            raw_name="bench",
            sets=[ParsedSet(weight=135, reps=5, count=2)],
        )
    ],
)


@pytest.fixture(autouse=True)
def callback_replies(monkeypatch):
    """Record toasts and message edits instead of calling Telegram."""
    replies = SimpleNamespace(answers=[], edits=[], markups=[])
    monkeypatch.setattr(
        app_module,
        "answer_callback_query",
        lambda callback_id, text=None: replies.answers.append((callback_id, text)),
    )
    monkeypatch.setattr(
        app_module,
        "edit_message_text",
        lambda chat_id, message_id, text, reply_markup=None: (
            replies.edits.append((chat_id, message_id, text)),
            replies.markups.append(reply_markup),
        ),
    )
    return replies


def parsed_message(conn, telegram_id=SENDER_ID, workout=LIFT):
    """A raw message already parsed and waiting for its buttons to be tapped."""
    user = conn.execute(
        """
        INSERT INTO users (telegram_id) VALUES (%s)
        ON CONFLICT (telegram_id) DO UPDATE SET telegram_id = EXCLUDED.telegram_id
        RETURNING id
        """,
        (telegram_id,),
    ).fetchone()
    return conn.execute(
        """
        INSERT INTO raw_messages
            (user_id, channel, external_id, text, parse_status, parse_result)
        VALUES (%s, 'telegram', %s, 'bench 135x5x2', 'parsed', %s)
        RETURNING id
        """,
        (user["id"], f"{telegram_id}:7", Jsonb(workout.model_dump(mode="json"))),
    ).fetchone()["id"]


def tap(data, *, sender=SENDER_ID, with_message=True):
    callback = {"id": "cb-1", "from": {"id": sender}, "data": data}
    if with_message:
        callback["message"] = {"message_id": 77, "chat": {"id": sender}}
    return {"update_id": 2, "callback_query": callback}


def status_of(conn, raw_message_id):
    return conn.execute(
        "SELECT parse_status FROM raw_messages WHERE id = %s", (raw_message_id,)
    ).fetchone()["parse_status"]


def count_activities(conn):
    return count(
        conn,
        "SELECT count(*) AS n FROM activities a JOIN users u ON u.id = a.user_id "
        "WHERE u.telegram_id = %s",
        (SENDER_ID,),
    )


def test_confirm_tap_logs_the_workout_and_rewrites_the_message(
    webhook_client, conn, callback_replies
):
    message_id = parsed_message(conn)

    response = post(webhook_client, tap(f"confirm:{message_id}"))

    assert response.status_code == 200
    assert status_of(conn, message_id) == "confirmed"
    assert count_activities(conn) == 1
    assert callback_replies.answers == [("cb-1", "Logged")]
    [(chat_id, edited_id, text)] = callback_replies.edits
    assert (chat_id, edited_id) == (SENDER_ID, 77)
    assert text.startswith("Logged ✓")


def test_cancel_tap_rejects_the_parse_and_writes_nothing(
    webhook_client, conn, callback_replies
):
    message_id = parsed_message(conn)

    post(webhook_client, tap(f"cancel:{message_id}"))

    assert status_of(conn, message_id) == "rejected"
    assert count_activities(conn) == 0
    assert callback_replies.edits == [(SENDER_ID, 77, "Cancelled")]


def test_a_second_tap_is_acknowledged_but_logs_nothing_more(
    webhook_client, conn, callback_replies
):
    message_id = parsed_message(conn)
    post(webhook_client, tap(f"confirm:{message_id}"))

    post(webhook_client, tap(f"confirm:{message_id}"))

    assert count_activities(conn) == 1
    assert callback_replies.answers[-1] == ("cb-1", "Already handled")
    assert callback_replies.edits[-1] == (SENDER_ID, 77, "Already handled")


def test_a_tap_without_the_secret_is_refused(webhook_client, conn, callback_replies):
    message_id = parsed_message(conn)

    response = post(webhook_client, tap(f"confirm:{message_id}"), secret=None)

    assert response.status_code == 401
    assert status_of(conn, message_id) == "parsed"
    assert callback_replies.answers == []


def test_a_tap_from_someone_not_allowlisted_is_ignored(
    webhook_client, conn, callback_replies
):
    message_id = parsed_message(conn)

    response = post(webhook_client, tap(f"confirm:{message_id}", sender=999))

    assert response.status_code == 200
    assert status_of(conn, message_id) == "parsed"
    assert callback_replies.answers == []


@pytest.mark.parametrize(
    "data", ["confirm:abc", "confirm:", "delete:1", "confirm:1; DROP TABLE x", "", None]
)
def test_malformed_button_data_is_ignored(webhook_client, callback_replies, data):
    response = post(webhook_client, tap(data))

    assert response.status_code == 200
    assert callback_replies.answers == []


def test_an_allowlisted_user_cannot_confirm_someone_elses_row(
    webhook_client, conn, callback_replies, monkeypatch
):
    other = 999111
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", f"{SENDER_ID},{other}")
    conn.execute("INSERT INTO users (telegram_id) VALUES (%s)", (SENDER_ID,))
    message_id = parsed_message(conn, telegram_id=other)  # belongs to `other`

    post(webhook_client, tap(f"confirm:{message_id}"))  # tapped by SENDER_ID

    assert status_of(conn, message_id) == "parsed"
    assert callback_replies.answers == [("cb-1", "Already handled")]


def test_a_tap_whose_save_fails_keeps_the_row_and_the_buttons(
    webhook_client, conn, callback_replies
):
    message_id = parsed_message(conn, workout=ParsedWorkout(kind="other"))

    response = post(webhook_client, tap(f"confirm:{message_id}"))

    assert response.status_code == 200
    assert status_of(conn, message_id) == "parsed"
    assert callback_replies.answers == [
        ("cb-1", "Couldn't save that. Try sending it again.")
    ]
    assert callback_replies.edits == []  # the message, and its buttons, are untouched


def test_a_tap_on_a_message_without_message_data_still_logs_and_answers(
    webhook_client, conn, callback_replies
):
    message_id = parsed_message(conn)

    post(webhook_client, tap(f"confirm:{message_id}", with_message=False))

    assert status_of(conn, message_id) == "confirmed"
    assert callback_replies.answers == [("cb-1", "Logged")]
    assert callback_replies.edits == []


def test_failed_acknowledgement_returns_502_and_the_retry_fixes_the_message(
    webhook_client, conn, callback_replies, monkeypatch
):
    message_id = parsed_message(conn)
    calls = []

    def flaky_answer(callback_id, text=None):
        calls.append(callback_id)
        if len(calls) == 1:
            raise TelegramSendError("Telegram returned 500")
        callback_replies.answers.append((callback_id, text))

    monkeypatch.setattr(app_module, "answer_callback_query", flaky_answer)

    first = post(webhook_client, tap(f"confirm:{message_id}"))
    retry = post(webhook_client, tap(f"confirm:{message_id}"))  # Telegram redelivers

    assert first.status_code == 502
    assert retry.status_code == 200
    assert count_activities(conn) == 1  # logged once, despite the failed reply
    assert callback_replies.edits == [(SENDER_ID, 77, "Already handled")]


# --- add and pick taps ---


def unresolved(raw_name, *, candidates=(), suggested=None):
    return ParsedExercise(
        name=None,
        raw_name=raw_name,
        candidates=list(candidates),
        suggested_name=suggested,
        sets=[ParsedSet(weight=60, reps=10)],
    )


def exercise_exists(conn, name):
    return (
        count(conn, "SELECT count(*) AS n FROM exercises WHERE name = %s", (name,)) == 1
    )


def test_add_tap_creates_the_exercise_and_offers_confirm(
    webhook_client, conn, callback_replies
):
    w = ParsedWorkout(
        kind="lift",
        exercises=[unresolved("db bench", suggested="dumbbell_bench_press")],
    )
    message_id = parsed_message(conn, workout=w)

    response = post(webhook_client, tap(f"add:{message_id}"))

    assert response.status_code == 200
    assert exercise_exists(conn, "dumbbell_bench_press")
    assert status_of(conn, message_id) == "parsed"  # not logged until Confirm
    assert callback_replies.answers == [("cb-1", "Added")]
    [(_, _, text)] = callback_replies.edits
    assert text.startswith("Log this?")
    assert "dumbbell_bench_press" in text
    assert callback_replies.markups == [confirm_keyboard(message_id)]


def test_pick_tap_resolves_the_exercise_and_offers_confirm(
    webhook_client, conn, callback_replies
):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    message_id = parsed_message(
        conn, workout=ParsedWorkout(kind="lift", exercises=[ambiguous])
    )

    post(webhook_client, tap(f"pick:{message_id}:0:1"))

    assert callback_replies.answers == [("cb-1", "Picked")]
    [(_, _, text)] = callback_replies.edits
    assert "squat" in text
    assert callback_replies.markups == [confirm_keyboard(message_id)]


def test_a_pick_can_lead_to_an_add_before_confirm(
    webhook_client, conn, callback_replies
):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    new = unresolved("curls", suggested="dumbbell_curl")
    w = ParsedWorkout(kind="lift", exercises=[ambiguous, new])
    message_id = parsed_message(conn, workout=w)

    post(webhook_client, tap(f"pick:{message_id}:0:0"))

    assert callback_replies.markups == [add_keyboard(message_id)]


def test_a_stale_add_after_confirming_is_acknowledged_and_does_nothing(
    webhook_client, conn, callback_replies
):
    message_id = parsed_message(conn)
    post(webhook_client, tap(f"confirm:{message_id}"))

    post(webhook_client, tap(f"add:{message_id}"))

    assert callback_replies.answers[-1] == ("cb-1", "Already handled")
    assert callback_replies.markups[-1] is None  # the buttons are gone, not re-offered


def test_a_pick_with_an_index_that_does_not_exist_changes_nothing(
    webhook_client, conn, callback_replies
):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    message_id = parsed_message(
        conn, workout=ParsedWorkout(kind="lift", exercises=[ambiguous])
    )

    post(webhook_client, tap(f"pick:{message_id}:0:9"))

    assert callback_replies.answers == [
        ("cb-1", "Couldn't save that. Try sending it again.")
    ]
    assert callback_replies.edits == []


@pytest.mark.parametrize(
    "data",
    ["pick:1", "pick:1:2", "pick:1:a:b", "confirm:1:2:3", "add:1:0:0", "pick:-1:0:0"],
)
def test_button_data_of_the_wrong_shape_is_ignored(
    webhook_client, callback_replies, data
):
    response = post(webhook_client, tap(data))

    assert response.status_code == 200
    assert callback_replies.answers == []
