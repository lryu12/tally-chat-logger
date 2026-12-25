from decimal import Decimal

import pytest
from psycopg.types.json import Jsonb

from tally_chat_logger.confirm import (
    add_exercises,
    cancel_workout,
    confirm_workout,
    pick_exercise,
)
from tally_chat_logger.parsing import (
    ParsedExercise,
    ParsedRun,
    ParsedSet,
    ParsedWorkout,
)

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


def insert_parsed(conn, user_id, workout=WORKOUT, status="parsed", external_id="555:1"):
    return conn.execute(
        """
        INSERT INTO raw_messages
            (user_id, channel, external_id, text, parse_status, parse_result)
        VALUES (%s, 'telegram', %s, 'bench 135x5x2', %s, %s)
        RETURNING id
        """,
        (user_id, external_id, status, Jsonb(workout.model_dump(mode="json"))),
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


# --- add_exercises and pick_exercise ---


def unresolved(raw_name, *, candidates=(), suggested=None):
    return ParsedExercise(
        name=None,
        raw_name=raw_name,
        candidates=list(candidates),
        suggested_name=suggested,
        sets=[ParsedSet(weight=60, reps=10)],
    )


def lift(*exercises):
    return ParsedWorkout(kind="lift", exercises=list(exercises))


def exercise_count(conn, name):
    return conn.execute(
        "SELECT count(*) AS n FROM exercises WHERE name = %s", (name,)
    ).fetchone()["n"]


def stored_result(conn, raw_message_id):
    row = conn.execute(
        "SELECT parse_result FROM raw_messages WHERE id = %s", (raw_message_id,)
    ).fetchone()
    return ParsedWorkout.model_validate(row["parse_result"])


def test_add_creates_the_suggested_exercise_and_fills_in_the_name(conn, user_id):
    w = lift(unresolved("db bench", suggested="dumbbell_bench_press"))
    message_id = insert_parsed(conn, user_id, workout=w)

    result = add_exercises(conn, user_id, message_id)

    assert [e.name for e in result.exercises] == ["dumbbell_bench_press"]
    assert exercise_count(conn, "dumbbell_bench_press") == 1
    assert stored_result(conn, message_id) == result
    assert result.exercises[0].suggested_name is None


def test_an_added_exercise_can_then_be_confirmed(conn, user_id):
    w = lift(unresolved("db bench", suggested="dumbbell_bench_press"))
    message_id = insert_parsed(conn, user_id, workout=w)
    add_exercises(conn, user_id, message_id)

    confirm_workout(conn, user_id, message_id)

    assert [s["name"] for s in sets(conn, user_id)] == ["dumbbell_bench_press"]


def test_add_falls_back_to_a_slug_of_what_was_typed(conn, user_id):
    message_id = insert_parsed(conn, user_id, workout=lift(unresolved("Hammer Curls")))

    result = add_exercises(conn, user_id, message_id)

    assert result.exercises[0].name == "hammer_curls"
    assert exercise_count(conn, "hammer_curls") == 1


def test_add_reuses_an_exercise_that_already_exists(conn, user_id):
    before = exercise_count(conn, "bench_press")
    w = lift(unresolved("bench", suggested="bench_press"))
    message_id = insert_parsed(conn, user_id, workout=w)

    result = add_exercises(conn, user_id, message_id)

    assert result.exercises[0].name == "bench_press"
    assert exercise_count(conn, "bench_press") == before == 1


@pytest.mark.parametrize(
    ("suggested", "stored"),
    [
        ("Dumbbell Bench Press!!", "dumbbell_bench_press"),
        ("x'); DROP TABLE exercises;--", "x_drop_table_exercises"),
        ("A" * 80, "a" * 50),
    ],
)
def test_the_models_suggested_name_is_never_stored_raw(
    conn, user_id, suggested, stored
):
    message_id = insert_parsed(
        conn, user_id, workout=lift(unresolved("thing", suggested=suggested))
    )

    result = add_exercises(conn, user_id, message_id)

    assert result.exercises[0].name == stored
    assert exercise_count(conn, stored) == 1


def test_adding_twice_changes_nothing_the_second_time(conn, user_id):
    w = lift(unresolved("db bench", suggested="dumbbell_bench_press"))
    message_id = insert_parsed(conn, user_id, workout=w)
    first = add_exercises(conn, user_id, message_id)

    second = add_exercises(conn, user_id, message_id)

    assert second == first
    assert exercise_count(conn, "dumbbell_bench_press") == 1


def test_add_leaves_an_ambiguous_exercise_for_the_user_to_pick(conn, user_id):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    new = unresolved("curls", suggested="dumbbell_curl")
    message_id = insert_parsed(conn, user_id, workout=lift(ambiguous, new))

    result = add_exercises(conn, user_id, message_id)

    assert result.exercises[0] == ambiguous
    assert result.exercises[1].name == "dumbbell_curl"


def test_add_with_an_unusable_name_creates_nothing_and_rolls_back(conn, user_id):
    fine = unresolved("curls", suggested="dumbbell_curl")
    junk = unresolved("???")
    message_id = insert_parsed(conn, user_id, workout=lift(fine, junk))

    with pytest.raises(ValueError):
        add_exercises(conn, user_id, message_id)

    assert exercise_count(conn, "dumbbell_curl") == 0  # the good one rolled back too
    assert [e.name for e in stored_result(conn, message_id).exercises] == [None, None]


def test_add_refuses_a_non_lift_and_other_peoples_rows(conn, user_id, other_user_id):
    other = insert_parsed(conn, user_id, workout=ParsedWorkout(kind="other"))
    with pytest.raises(ValueError):
        add_exercises(conn, user_id, other)

    mine = insert_parsed(
        conn, user_id, workout=lift(unresolved("curls")), external_id="555:2"
    )
    assert add_exercises(conn, other_user_id, mine) is None
    assert exercise_count(conn, "curls") == 0


@pytest.mark.parametrize("status", ["pending", "confirmed", "rejected", "failed"])
def test_add_only_works_on_a_parsed_row(conn, user_id, status):
    message_id = insert_parsed(
        conn, user_id, workout=lift(unresolved("curls")), status=status
    )

    assert add_exercises(conn, user_id, message_id) is None
    assert exercise_count(conn, "curls") == 0


def test_pick_resolves_the_chosen_candidate(conn, user_id):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    keep = unresolved("deadlifts", candidates=["deadlift", "romanian_deadlift"])
    message_id = insert_parsed(conn, user_id, workout=lift(ambiguous, keep))

    result = pick_exercise(conn, user_id, message_id, 0, 1)

    assert result.exercises[0].name == "squat"  # candidate index 1
    assert result.exercises[0].candidates == []
    assert result.exercises[1] == keep  # the other ambiguity is untouched
    assert stored_result(conn, message_id) == result


def test_a_picked_exercise_can_then_be_confirmed(conn, user_id):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    message_id = insert_parsed(conn, user_id, workout=lift(ambiguous))
    pick_exercise(conn, user_id, message_id, 0, 0)

    confirm_workout(conn, user_id, message_id)

    assert [s["name"] for s in sets(conn, user_id)] == ["bench_press"]


def test_a_repeated_pick_does_not_change_the_choice(conn, user_id):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    message_id = insert_parsed(conn, user_id, workout=lift(ambiguous))
    first = pick_exercise(conn, user_id, message_id, 0, 0)

    again = pick_exercise(conn, user_id, message_id, 0, 1)  # a stale, different button

    assert again == first
    assert again.exercises[0].name == "bench_press"


@pytest.mark.parametrize(
    ("exercise_index", "candidate_index"), [(1, 0), (-1, 0), (0, 2), (0, -1)]
)
def test_pick_rejects_indexes_that_do_not_exist(
    conn, user_id, exercise_index, candidate_index
):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    message_id = insert_parsed(conn, user_id, workout=lift(ambiguous))

    with pytest.raises(ValueError):
        pick_exercise(conn, user_id, message_id, exercise_index, candidate_index)

    assert stored_result(conn, message_id).exercises[0].name is None


def test_pick_refuses_other_peoples_rows_and_settled_ones(conn, user_id, other_user_id):
    ambiguous = unresolved("bench", candidates=["bench_press", "squat"])
    message_id = insert_parsed(conn, user_id, workout=lift(ambiguous))

    assert pick_exercise(conn, other_user_id, message_id, 0, 0) is None
    assert stored_result(conn, message_id).exercises[0].name is None

    cancel_workout(conn, user_id, message_id)
    assert pick_exercise(conn, user_id, message_id, 0, 0) is None


# --- runs ---


def run_workout(**kwargs):
    return ParsedWorkout(kind="run", run=ParsedRun(**kwargs))


def runs_of(conn, user_id):
    return conn.execute(
        """
        SELECT a.type, a.source, a.external_id, a.raw_message_id, a.occurred_at,
               r.distance_m, r.duration_s, r.avg_heart_rate
        FROM activities a JOIN runs r ON r.activity_id = a.id
        WHERE a.user_id = %s
        """,
        (user_id,),
    ).fetchall()


def test_confirming_a_run_writes_the_activity_and_the_run(conn, user_id):
    w = run_workout(distance=5, distance_unit="km", time="27:40", avg_heart_rate=152)
    message_id = insert_parsed(conn, user_id, workout=w)

    result = confirm_workout(conn, user_id, message_id)

    assert result == w
    assert status_of(conn, message_id) == "confirmed"
    [run] = runs_of(conn, user_id)
    assert (run["type"], run["source"], run["external_id"]) == (
        "run",
        "telegram",
        "555:1",
    )
    assert run["raw_message_id"] == message_id
    assert (run["distance_m"], run["duration_s"], run["avg_heart_rate"]) == (
        Decimal("5000.00"),
        1660,
        152,
    )


def test_a_run_without_a_heart_rate_stores_null(conn, user_id):
    message_id = insert_parsed(
        conn, user_id, workout=run_workout(distance=10, time="52:10")
    )

    confirm_workout(conn, user_id, message_id)

    [run] = runs_of(conn, user_id)
    assert run["avg_heart_rate"] is None
    assert run["distance_m"] == Decimal("10000.00")  # no unit, so the default: km


def test_a_pace_and_miles_are_converted_before_storing(conn, user_id):
    w = run_workout(distance="3.1", distance_unit="mi", pace="9:15")
    message_id = insert_parsed(conn, user_id, workout=w)

    confirm_workout(conn, user_id, message_id)

    [run] = runs_of(conn, user_id)
    assert (run["distance_m"], run["duration_s"]) == (Decimal("4988.97"), 1721)


def test_a_run_is_dated_when_the_message_arrived(conn, user_id):
    message_id = insert_parsed(
        conn, user_id, workout=run_workout(distance=5, time="27:40")
    )
    received_at = conn.execute(
        "SELECT received_at FROM raw_messages WHERE id = %s", (message_id,)
    ).fetchone()["received_at"]

    confirm_workout(conn, user_id, message_id)

    assert runs_of(conn, user_id)[0]["occurred_at"] == received_at


def test_confirming_a_run_twice_writes_one_run_and_no_lift_sets(conn, user_id):
    message_id = insert_parsed(
        conn, user_id, workout=run_workout(distance=5, time="27:40")
    )
    confirm_workout(conn, user_id, message_id)

    assert confirm_workout(conn, user_id, message_id) is None

    assert len(runs_of(conn, user_id)) == 1
    assert sets(conn, user_id) == []


def test_cancelling_a_run_writes_nothing(conn, user_id):
    message_id = insert_parsed(
        conn, user_id, workout=run_workout(distance=5, time="27:40")
    )

    assert cancel_workout(conn, user_id, message_id) is True

    assert status_of(conn, message_id) == "rejected"
    assert runs_of(conn, user_id) == []


def test_a_stored_run_that_cannot_be_converted_rolls_back_and_stays_parsed(
    conn, user_id
):
    # Distance 0.001 m rounds to 0.00, which the table forbids; nothing may be kept.
    bad = ParsedWorkout(
        kind="run", run=ParsedRun(distance="0.001", distance_unit="m", time="0:30")
    )
    message_id = insert_parsed(conn, user_id, workout=bad)

    with pytest.raises(ValueError):
        confirm_workout(conn, user_id, message_id)

    assert status_of(conn, message_id) == "parsed"
    assert runs_of(conn, user_id) == []


def test_exercise_buttons_do_nothing_for_a_run(conn, user_id):
    message_id = insert_parsed(
        conn, user_id, workout=run_workout(distance=5, time="27:40")
    )

    with pytest.raises(ValueError):
        add_exercises(conn, user_id, message_id)
    with pytest.raises(ValueError):
        pick_exercise(conn, user_id, message_id, 0, 0)

    assert status_of(conn, message_id) == "parsed"
