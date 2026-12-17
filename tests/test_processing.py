import pytest

from tally_chat_logger import processing
from tally_chat_logger.llm import ParseError
from tally_chat_logger.parsing import ParsedExercise, ParsedSet, ParsedWorkout
from tally_chat_logger.processing import process_message

WORKOUT = ParsedWorkout(
    kind="lift",
    exercises=[
        ParsedExercise(
            name="bench_press",
            raw_name="bench",
            sets=[ParsedSet(weight="137.5", reps=5, count=3)],
        )
    ],
)


@pytest.fixture(autouse=True)
def sent_messages(monkeypatch):
    """Record bot messages instead of calling Telegram: (chat_id, text, keyboard)."""
    sent = []

    def fake_send(chat_id, text, reply_markup=None):
        sent.append((chat_id, text, reply_markup))

    monkeypatch.setattr(processing, "send_message", fake_send)
    return sent


@pytest.fixture
def parse_calls(monkeypatch):
    """Stub the LLM: records (text, known_exercises) and returns WORKOUT."""
    calls = []

    def fake_parse(text, known_exercises):
        calls.append((text, known_exercises))
        return WORKOUT

    monkeypatch.setattr(processing, "parse_workout", fake_parse)
    return calls


def insert_message(conn, user_id, text="bench 137.5x5x3", status="pending"):
    return conn.execute(
        """
        INSERT INTO raw_messages (user_id, channel, external_id, text, parse_status)
        VALUES (%s, 'telegram', '555:1', %s, %s)
        RETURNING id
        """,
        (user_id, text, status),
    ).fetchone()["id"]


def fetch(conn, raw_message_id):
    return conn.execute(
        "SELECT parse_status, parse_result FROM raw_messages WHERE id = %s",
        (raw_message_id,),
    ).fetchone()


def test_parsed_result_is_stored_and_validates_back(conn, user_id, parse_calls):
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    row = fetch(conn, message_id)
    assert row["parse_status"] == "parsed"
    assert ParsedWorkout.model_validate(row["parse_result"]) == WORKOUT


def test_known_exercises_come_from_the_exercises_table(conn, user_id, parse_calls):
    process_message(conn, insert_message(conn, user_id))

    text, known = parse_calls[0]
    assert text == "bench 137.5x5x3"
    assert {"bench_press", "squat"} <= set(known)  # seeded by the lift migration


def test_parse_error_marks_the_row_failed(conn, user_id, monkeypatch):
    def broken(text, known_exercises):
        raise ParseError("Anthropic call failed: APIConnectionError")

    monkeypatch.setattr(processing, "parse_workout", broken)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    row = fetch(conn, message_id)
    assert row["parse_status"] == "failed"
    assert row["parse_result"] is None


def test_bot_commands_are_ignored_without_calling_the_model(conn, user_id, parse_calls):
    message_id = insert_message(conn, user_id, text="/start")

    process_message(conn, message_id)

    assert fetch(conn, message_id)["parse_status"] == "ignored"
    assert parse_calls == []


@pytest.mark.parametrize("status", ["parsed", "confirmed", "rejected", "failed"])
def test_a_row_no_longer_pending_is_left_alone(conn, user_id, parse_calls, status):
    message_id = insert_message(conn, user_id, status=status)

    process_message(conn, message_id)

    assert fetch(conn, message_id)["parse_status"] == status
    assert parse_calls == []


def test_a_result_that_lands_during_the_model_call_wins(conn, user_id, monkeypatch):
    message_id = insert_message(conn, user_id)

    def parse_while_another_run_finishes(text, known_exercises):
        conn.execute(
            "UPDATE raw_messages SET parse_status = 'confirmed' WHERE id = %s",
            (message_id,),
        )
        return WORKOUT

    monkeypatch.setattr(processing, "parse_workout", parse_while_another_run_finishes)

    process_message(conn, message_id)

    row = fetch(conn, message_id)
    assert row["parse_status"] == "confirmed"
    assert row["parse_result"] is None  # our late write did not overwrite


def test_parsed_lift_sends_summary_with_buttons_to_the_chat(
    conn, user_id, parse_calls, sent_messages
):
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    [(chat_id, text, keyboard)] = sent_messages
    assert chat_id == 555
    assert text.startswith("Log this?")
    assert keyboard["inline_keyboard"][0][0]["callback_data"] == f"confirm:{message_id}"


def test_failed_parse_sends_a_retry_hint_without_buttons(
    conn, user_id, sent_messages, monkeypatch
):
    def broken(text, known_exercises):
        raise ParseError("boom")

    monkeypatch.setattr(processing, "parse_workout", broken)

    process_message(conn, insert_message(conn, user_id))

    [(_, text, keyboard)] = sent_messages
    assert "reword" in text
    assert keyboard is None


def test_ignored_command_sends_nothing(conn, user_id, parse_calls, sent_messages):
    process_message(conn, insert_message(conn, user_id, text="/start"))

    assert sent_messages == []


def test_a_run_that_lost_the_race_sends_nothing(
    conn, user_id, sent_messages, monkeypatch
):
    message_id = insert_message(conn, user_id)

    def parse_while_another_run_finishes(text, known_exercises):
        conn.execute(
            "UPDATE raw_messages SET parse_status = 'confirmed' WHERE id = %s",
            (message_id,),
        )
        return WORKOUT

    monkeypatch.setattr(processing, "parse_workout", parse_while_another_run_finishes)

    process_message(conn, message_id)

    assert sent_messages == []


def test_a_failed_send_does_not_undo_the_stored_result(
    conn, user_id, parse_calls, monkeypatch
):
    def down(chat_id, text, reply_markup=None):
        raise processing.TelegramSendError("Telegram returned 500")

    monkeypatch.setattr(processing, "send_message", down)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)  # must not raise

    assert fetch(conn, message_id)["parse_status"] == "parsed"
