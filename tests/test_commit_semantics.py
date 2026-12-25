"""What survives a request, seen from a second connection.

The other webhook tests share one connection that is always inside a transaction,
so they cannot tell a write that was committed from one that was rolled back when
the request's connection closed. These use the real get_conn and look from outside.
They commit real rows to the dev database under one throwaway user, which is
deleted afterwards (the delete cascades to its messages, activities, and sets).
"""

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tally_chat_logger import app as app_module
from tally_chat_logger.app import app
from tally_chat_logger.db import connect
from tally_chat_logger.parsing import (
    ParsedExercise,
    ParsedRun,
    ParsedSet,
    ParsedWorkout,
)

TG_ID = 987654322
SECRET = "commit-test-secret"

WORKOUT = ParsedWorkout(
    kind="lift",
    exercises=[
        ParsedExercise(
            name="bench_press",
            raw_name="bench",
            sets=[ParsedSet(weight=155, reps=5, count=3)],
        )
    ],
)


@pytest.fixture
def committed_user(monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", str(TG_ID))
    for name in ("send_message", "answer_callback_query", "edit_message_text"):
        monkeypatch.setattr(app_module, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(app_module, "parse_in_background", lambda *args: None)

    setup = connect()
    setup.autocommit = True
    setup.execute("DELETE FROM users WHERE telegram_id = %s", (TG_ID,))  # a crashed run
    user_id = setup.execute(
        "INSERT INTO users (telegram_id) VALUES (%s) RETURNING id", (TG_ID,)
    ).fetchone()["id"]
    yield setup, user_id
    setup.execute("DELETE FROM users WHERE telegram_id = %s", (TG_ID,))
    setup.close()


def parsed_message(setup, user_id):
    return setup.execute(
        """
        INSERT INTO raw_messages
            (user_id, channel, external_id, text, parse_status, parse_result)
        VALUES (%s, 'telegram', %s, 'bench 155x5x3', 'parsed', %s)
        RETURNING id
        """,
        (user_id, f"{TG_ID}:1", Jsonb(WORKOUT.model_dump(mode="json"))),
    ).fetchone()["id"]


def tap(data):
    return {
        "update_id": 1,
        "callback_query": {
            "id": "cb",
            "from": {"id": TG_ID},
            "message": {"message_id": 5, "chat": {"id": TG_ID}},
            "data": data,
        },
    }


def post(update):
    return TestClient(app).post(
        "/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
        json=update,
    )


def from_outside(sql, params):
    """Run a query on a brand-new connection: it sees only committed data."""
    with connect() as other:
        return other.execute(sql, params).fetchone()


def test_a_confirm_tap_is_still_there_after_the_request(committed_user):
    setup, user_id = committed_user
    message_id = parsed_message(setup, user_id)

    assert post(tap(f"confirm:{message_id}")).status_code == 200

    status = from_outside(
        "SELECT parse_status FROM raw_messages WHERE id = %s", (message_id,)
    )
    activities = from_outside(
        "SELECT count(*) AS n FROM activities WHERE user_id = %s", (user_id,)
    )
    sets = from_outside(
        """
        SELECT count(*) AS n FROM lift_sets s
        JOIN activities a ON a.id = s.activity_id WHERE a.user_id = %s
        """,
        (user_id,),
    )
    assert status["parse_status"] == "confirmed"
    assert activities["n"] == 1
    assert sets["n"] == 3


def test_a_cancel_tap_is_still_there_after_the_request(committed_user):
    setup, user_id = committed_user
    message_id = parsed_message(setup, user_id)

    post(tap(f"cancel:{message_id}"))

    status = from_outside(
        "SELECT parse_status FROM raw_messages WHERE id = %s", (message_id,)
    )
    assert status["parse_status"] == "rejected"


def test_a_stored_message_is_still_there_after_the_request(committed_user):
    update = {
        "update_id": 2,
        "message": {
            "message_id": 9,
            "from": {"id": TG_ID},
            "chat": {"id": TG_ID},
            "text": "bench 155x5x3",
        },
    }

    assert post(update).status_code == 200

    stored = from_outside(
        "SELECT count(*) AS n FROM raw_messages WHERE external_id = %s",
        (f"{TG_ID}:9",),
    )
    assert stored["n"] == 1


def test_a_confirmed_run_is_still_there_after_the_request(committed_user):
    setup, user_id = committed_user
    run = ParsedWorkout(
        kind="run",
        run=ParsedRun(distance=5, distance_unit="km", time="27:40", avg_heart_rate=152),
    )
    message_id = setup.execute(
        """
        INSERT INTO raw_messages
            (user_id, channel, external_id, text, parse_status, parse_result)
        VALUES (%s, 'telegram', %s, 'ran 5k in 27:40', 'parsed', %s)
        RETURNING id
        """,
        (user_id, f"{TG_ID}:3", Jsonb(run.model_dump(mode="json"))),
    ).fetchone()["id"]

    assert post(tap(f"confirm:{message_id}")).status_code == 200

    stored = from_outside(
        """
        SELECT r.distance_m, r.duration_s, r.avg_heart_rate
        FROM runs r JOIN activities a ON a.id = r.activity_id
        WHERE a.user_id = %s
        """,
        (user_id,),
    )
    assert (
        int(stored["distance_m"]),
        stored["duration_s"],
        stored["avg_heart_rate"],
    ) == (
        5000,
        1660,
        152,
    )
