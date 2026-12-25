import pytest

from tally_chat_logger import processing
from tally_chat_logger.llm import ParseError, ParseUnavailable
from tally_chat_logger.parsing import (
    ParsedExercise,
    ParsedRun,
    ParsedSet,
    ParsedWorkout,
)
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


def test_a_name_the_model_invented_is_treated_as_a_new_exercise(
    conn, user_id, sent_messages, monkeypatch
):
    invented = ParsedWorkout(
        kind="lift",
        exercises=[
            ParsedExercise(
                name="bench_press",
                raw_name="bench",
                sets=[ParsedSet(weight=135, reps=5)],
            ),
            ParsedExercise(
                name="zercher_squat",  # not in the exercises table
                raw_name="zercher",
                sets=[ParsedSet(weight=95, reps=5)],
            ),
        ],
    )
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: invented)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    stored = ParsedWorkout.model_validate(fetch(conn, message_id)["parse_result"])
    assert [e.name for e in stored.exercises] == ["bench_press", None]
    [(_, text, keyboard)] = sent_messages
    assert "zercher" in text
    # Not confirmable as it stands, so the user is offered Add, not Confirm.
    assert keyboard["inline_keyboard"][0][0]["callback_data"] == f"add:{message_id}"


def test_an_unavailable_parser_leaves_the_row_pending_and_blames_us_not_the_message(
    conn, user_id, sent_messages, monkeypatch
):
    def down(text, known_exercises):
        raise ParseUnavailable("Anthropic call failed: AuthenticationError")

    monkeypatch.setattr(processing, "parse_workout", down)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    row = fetch(conn, message_id)
    assert row["parse_status"] == "pending"  # retryable, not marked failed
    assert row["parse_result"] is None
    [(chat_id, text, keyboard)] = sent_messages
    assert chat_id == 555
    assert "reword" not in text  # the wording was fine
    assert "send it again" in text
    assert keyboard is None


def test_a_pending_row_can_be_parsed_after_an_outage(conn, user_id, monkeypatch):
    calls = []

    def flaky(text, known_exercises):
        calls.append(text)
        if len(calls) == 1:
            raise ParseUnavailable("Anthropic call failed: APIConnectionError")
        return WORKOUT

    monkeypatch.setattr(processing, "parse_workout", flaky)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)  # outage
    process_message(conn, message_id)  # retry

    assert fetch(conn, message_id)["parse_status"] == "parsed"


def lift_with(exercise):
    return ParsedWorkout(kind="lift", exercises=[exercise])


def ambiguous_bench(candidates):
    return ParsedExercise(
        name=None,
        raw_name="bench",
        candidates=candidates,
        sets=[ParsedSet(weight=155, reps=3)],
    )


def test_an_ambiguous_exercise_asks_which_one_with_a_button_per_candidate(
    conn, user_id, sent_messages, monkeypatch
):
    workout = lift_with(ambiguous_bench(["bench_press", "squat"]))
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: workout)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    stored = ParsedWorkout.model_validate(fetch(conn, message_id)["parse_result"])
    assert stored.exercises[0].candidates == ["bench_press", "squat"]
    [(_, text, keyboard)] = sent_messages
    assert '"bench"' in text
    data = [row[0]["callback_data"] for row in keyboard["inline_keyboard"]]
    assert data == [
        f"pick:{message_id}:0:0",
        f"pick:{message_id}:0:1",
        f"cancel:{message_id}",
    ]


def test_candidates_the_model_invented_are_dropped(conn, user_id, monkeypatch):
    # Only one known name is left, so it is not ambiguous: it becomes a new exercise.
    workout = lift_with(ambiguous_bench(["bench_press", "zercher_press"]))
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: workout)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    stored = ParsedWorkout.model_validate(fetch(conn, message_id)["parse_result"])
    assert stored.exercises[0].candidates == []
    assert stored.exercises[0].is_new


def test_duplicate_candidates_are_collapsed(conn, user_id, monkeypatch):
    workout = lift_with(ambiguous_bench(["squat", "squat", "bench_press"]))
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: workout)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    stored = ParsedWorkout.model_validate(fetch(conn, message_id)["parse_result"])
    assert stored.exercises[0].candidates == ["squat", "bench_press"]


def test_a_resolved_exercise_drops_leftover_candidates_and_suggestions(
    conn, user_id, monkeypatch
):
    messy = ParsedExercise(
        name="squat",
        raw_name="sq",
        candidates=["bench_press", "squat"],
        suggested_name="back_squat",
        sets=[ParsedSet(weight=225, reps=5)],
    )
    monkeypatch.setattr(
        processing, "parse_workout", lambda text, known: lift_with(messy)
    )
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    stored = ParsedWorkout.model_validate(fetch(conn, message_id)["parse_result"])
    assert stored.exercises[0].candidates == []
    assert stored.exercises[0].suggested_name is None


def test_a_parsed_run_is_stored_and_offered_with_confirm_buttons(
    conn, user_id, sent_messages, monkeypatch
):
    w = ParsedWorkout(
        kind="run",
        run=ParsedRun(distance=5, distance_unit="km", time="27:40", avg_heart_rate=152),
    )
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: w)
    message_id = insert_message(conn, user_id, text="ran 5k in 27:40 hr 152")

    process_message(conn, message_id)

    row = fetch(conn, message_id)
    assert row["parse_status"] == "parsed"
    assert ParsedWorkout.model_validate(row["parse_result"]) == w
    [(_, text, keyboard)] = sent_messages
    assert "Run — 5 km in 27:40 (5:32/km), avg HR 152" in text
    assert keyboard["inline_keyboard"][0][0]["callback_data"] == f"confirm:{message_id}"


def test_a_run_that_cannot_be_converted_fails_now_instead_of_offering_confirm(
    conn, user_id, sent_messages, monkeypatch
):
    unusable = ParsedWorkout(
        kind="run", run=ParsedRun(distance="0.001", distance_unit="m", time="0:30")
    )
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: unusable)
    message_id = insert_message(conn, user_id)

    process_message(conn, message_id)

    assert fetch(conn, message_id)["parse_status"] == "failed"
    [(_, text, keyboard)] = sent_messages
    assert "reword" in text
    assert keyboard is None


def test_a_bare_pace_logged_as_a_time_is_fixed_before_the_user_sees_it(
    conn, user_id, sent_messages, monkeypatch
):
    # "5k 5:43": the model called it a time. The summary must show the real run.
    w = ParsedWorkout(
        kind="run", run=ParsedRun(distance=5, distance_unit="km", time="5:43")
    )
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: w)

    process_message(conn, insert_message(conn, user_id, text="5k 5:43"))

    [(_, text, keyboard)] = sent_messages
    assert "Run — 5 km in 28:35 (5:43/km)" in text
    assert keyboard is not None


def test_a_run_that_is_not_believable_fails_instead_of_offering_confirm(
    conn, user_id, sent_messages, monkeypatch
):
    w = ParsedWorkout(
        kind="run", run=ParsedRun(distance=5, distance_unit="km", time="1:30")
    )
    monkeypatch.setattr(processing, "parse_workout", lambda text, known: w)
    message_id = insert_message(conn, user_id, text="5k 1:30")

    process_message(conn, message_id)

    assert fetch(conn, message_id)["parse_status"] == "failed"
    assert sent_messages[0][2] is None
