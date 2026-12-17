from decimal import Decimal

import pytest
from psycopg.types.json import Jsonb

from tally_chat_logger.confirm import cancel_workout, confirm_workout
from tally_chat_logger.parsing import ParsedExercise, ParsedSet, ParsedWorkout

WORKOUT = ParsedWorkout(
    kind="lift",
    exercises=[
        ParsedExercise(
            name="bench_press",
            raw_name="bench",
            sets=[
                ParsedSet(weight=135, reps=5, count=2),
                ParsedSet(weight=100, unit="kg", reps=3),
            ],
        ),
        ParsedExercise(
            name="squat", raw_name="sq", sets=[ParsedSet(weight=225, reps=5)]
        ),
    ],
)


def insert_parsed(conn, user_id, workout=WORKOUT, status="parsed"):
    return conn.execute(
        """
        INSERT INTO raw_messages
            (user_id, channel, external_id, text, parse_status, parse_result)
        VALUES (%s, 'telegram', '555:1', 'bench 135x5x2', %s, %s)
        RETURNING id
        """,
        (user_id, status, Jsonb(workout.model_dump(mode="json"))),
    ).fetchone()["id"]


def status_of(conn, raw_message_id):
    return conn.execute(
        "SELECT parse_status FROM raw_messages WHERE id = %s", (raw_message_id,)
    ).fetchone()["parse_status"]


def activities(conn, user_id):
    return conn.execute(
        "SELECT * FROM activities WHERE user_id = %s", (user_id,)
    ).fetchall()


def sets(conn, user_id):
    return conn.execute(
        """
        SELECT e.name, s.set_index, s.weight_lb, s.reps
        FROM lift_sets s
        JOIN exercises e ON e.id = s.exercise_id
        JOIN activities a ON a.id = s.activity_id
        WHERE a.user_id = %s
        ORDER BY e.name, s.set_index
        """,
        (user_id,),
    ).fetchall()


@pytest.fixture
def other_user_id(conn):
    return conn.execute(
        "INSERT INTO users (telegram_id) VALUES (%s) RETURNING id", (999111,)
    ).fetchone()["id"]


def test_confirm_writes_the_activity_and_its_sets(conn, user_id):
    message_id = insert_parsed(conn, user_id)

    result = confirm_workout(conn, user_id, message_id)

    assert result == WORKOUT
    assert status_of(conn, message_id) == "confirmed"
    [activity] = activities(conn, user_id)
    assert (activity["type"], activity["source"], activity["external_id"]) == (
        "lift",
        "telegram",
        "555:1",
    )
    assert activity["raw_message_id"] == message_id
    assert [
        (s["name"], s["set_index"], s["weight_lb"], s["reps"])
        for s in sets(conn, user_id)
    ] == [
        ("bench_press", 1, Decimal("135.00"), 5),
        ("bench_press", 2, Decimal("135.00"), 5),
        ("bench_press", 3, Decimal("220.46"), 3),  # 100 kg, in the same exercise
        ("squat", 1, Decimal("225.00"), 5),
    ]


def test_occurred_at_is_when_the_message_arrived(conn, user_id):
    message_id = insert_parsed(conn, user_id)
    received_at = conn.execute(
        "SELECT received_at FROM raw_messages WHERE id = %s", (message_id,)
    ).fetchone()["received_at"]

    confirm_workout(conn, user_id, message_id)

    assert activities(conn, user_id)[0]["occurred_at"] == received_at


def test_a_second_confirm_does_nothing(conn, user_id):
    message_id = insert_parsed(conn, user_id)
    confirm_workout(conn, user_id, message_id)

    assert confirm_workout(conn, user_id, message_id) is None

    assert len(activities(conn, user_id)) == 1
    assert len(sets(conn, user_id)) == 4


@pytest.mark.parametrize("status", ["pending", "failed", "rejected", "ignored"])
def test_only_a_parsed_row_can_be_confirmed(conn, user_id, status):
    message_id = insert_parsed(conn, user_id, status=status)

    assert confirm_workout(conn, user_id, message_id) is None

    assert status_of(conn, message_id) == status
    assert activities(conn, user_id) == []


def test_another_users_row_cannot_be_confirmed(conn, user_id, other_user_id):
    message_id = insert_parsed(conn, user_id)

    assert confirm_workout(conn, other_user_id, message_id) is None

    assert status_of(conn, message_id) == "parsed"
    assert activities(conn, user_id) == []


def test_a_non_lift_cannot_be_confirmed_and_rolls_back(conn, user_id):
    message_id = insert_parsed(conn, user_id, workout=ParsedWorkout(kind="other"))

    with pytest.raises(ValueError, match="lift"):
        confirm_workout(conn, user_id, message_id)

    assert status_of(conn, message_id) == "parsed"
    assert activities(conn, user_id) == []


def test_an_exercise_missing_from_the_table_rolls_everything_back(conn, user_id):
    invented = ParsedWorkout(
        kind="lift",
        exercises=[
            ParsedExercise(
                name="not_in_the_table",
                raw_name="x",
                sets=[ParsedSet(weight=20, reps=10)],
            )
        ],
    )
    message_id = insert_parsed(conn, user_id, workout=invented)

    with pytest.raises(ValueError, match="not_in_the_table"):
        confirm_workout(conn, user_id, message_id)

    assert status_of(conn, message_id) == "parsed"
    assert activities(conn, user_id) == []


def test_cancel_marks_the_row_rejected_and_writes_nothing(conn, user_id):
    message_id = insert_parsed(conn, user_id)

    assert cancel_workout(conn, user_id, message_id) is True

    assert status_of(conn, message_id) == "rejected"
    assert activities(conn, user_id) == []


def test_cancel_after_confirm_or_twice_does_nothing(conn, user_id):
    confirmed = insert_parsed(conn, user_id)
    confirm_workout(conn, user_id, confirmed)

    assert cancel_workout(conn, user_id, confirmed) is False
    assert status_of(conn, confirmed) == "confirmed"


def test_another_users_row_cannot_be_cancelled(conn, user_id, other_user_id):
    message_id = insert_parsed(conn, user_id)

    assert cancel_workout(conn, other_user_id, message_id) is False

    assert status_of(conn, message_id) == "parsed"
