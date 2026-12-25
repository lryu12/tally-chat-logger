"""What happens when the user taps Add, a pick, Confirm, or Cancel on a parsed workout."""

import psycopg
from psycopg.types.json import Jsonb

from tally_chat_logger.activities import insert_run
from tally_chat_logger.parsing import (
    ParsedExercise,
    ParsedWorkout,
    to_lift_rows,
    to_run_values,
)


def add_exercises(
    conn: psycopg.Connection, user_id: int, raw_message_id: int
) -> ParsedWorkout | None:
    """Create the new exercises the parser found, and fill in their names.

    Each new exercise becomes a row in `exercises` named by ParsedExercise.new_name
    (the model's suggestion, slugged); if that name already exists it is reused, not
    duplicated. Ambiguous exercises are left for pick_exercise. Returns the updated
    workout, or None if the row is missing, someone else's, or no longer 'parsed'.
    Safe to repeat: a second call finds nothing left to add. Raises ValueError if a
    name can't be made or the stored result is unusable; everything rolls back.
    """
    with conn.transaction():
        workout = _load_parsed(conn, user_id, raw_message_id)
        if workout is None:
            return None

        resolved = []
        for exercise in workout.exercises:
            if exercise.is_new:
                name = exercise.new_name()
                conn.execute(
                    "INSERT INTO exercises (name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
                    (name,),
                )
                exercise = exercise.model_copy(
                    update={"name": name, "candidates": [], "suggested_name": None}
                )
            resolved.append(exercise)
        return _save_parsed(conn, raw_message_id, workout, resolved)


def pick_exercise(
    conn: psycopg.Connection,
    user_id: int,
    raw_message_id: int,
    exercise_index: int,
    candidate_index: int,
) -> ParsedWorkout | None:
    """Resolve an ambiguous exercise to one of its candidates.

    The indexes come from the button; the name comes from the stored row, never
    from the client. Returns the updated workout, or None if the row is missing,
    someone else's, or no longer 'parsed'. Picking again for an exercise that is
    already resolved changes nothing. Raises ValueError for an index that doesn't
    exist.
    """
    with conn.transaction():
        workout = _load_parsed(conn, user_id, raw_message_id)
        if workout is None:
            return None

        if not 0 <= exercise_index < len(workout.exercises):
            raise ValueError("no such exercise")
        exercise = workout.exercises[exercise_index]
        if exercise.name is not None:
            return workout  # a repeated tap
        if not 0 <= candidate_index < len(exercise.candidates):
            raise ValueError("no such candidate")

        picked = exercise.model_copy(
            update={
                "name": exercise.candidates[candidate_index],
                "candidates": [],
                "suggested_name": None,
            }
        )
        resolved = list(workout.exercises)
        resolved[exercise_index] = picked
        return _save_parsed(conn, raw_message_id, workout, resolved)


def _load_parsed(
    conn: psycopg.Connection, user_id: int, raw_message_id: int
) -> ParsedWorkout | None:
    """The parsed lift on a row this user owns that is still 'parsed', locked so two
    taps at once take turns. None if there isn't one; ValueError if it can't be used."""
    row = conn.execute(
        """
        SELECT parse_result FROM raw_messages
        WHERE id = %s AND user_id = %s AND parse_status = 'parsed'
        FOR UPDATE
        """,
        (raw_message_id, user_id),
    ).fetchone()
    if row is None:
        return None
    workout = ParsedWorkout.model_validate(row["parse_result"])
    if workout.kind != "lift":
        raise ValueError("only lift workouts have exercises to resolve")
    return workout


def _save_parsed(
    conn: psycopg.Connection,
    raw_message_id: int,
    workout: ParsedWorkout,
    exercises: list[ParsedExercise],
) -> ParsedWorkout:
    updated = workout.model_copy(update={"exercises": exercises})
    conn.execute(
        "UPDATE raw_messages SET parse_result = %s WHERE id = %s",
        (Jsonb(updated.model_dump(mode="json")), raw_message_id),
    )
    return updated


def confirm_workout(
    conn: psycopg.Connection, user_id: int, raw_message_id: int
) -> ParsedWorkout | None:
    """Write the parsed workout: a lift as an activity with its lift_sets, a run as an
    activity with its runs row.

    Returns the workout, or None if there was nothing to confirm: the row doesn't
    exist, belongs to another user, or is no longer 'parsed' (a double tap or a
    redelivered callback). Raises ValueError if the stored result can't be
    written; everything rolls back, so the row stays 'parsed'.
    """
    with conn.transaction():
        # The status flip is the guard: only one caller can move parsed -> confirmed.
        row = conn.execute(
            """
            UPDATE raw_messages SET parse_status = 'confirmed'
            WHERE id = %s AND user_id = %s AND parse_status = 'parsed'
            RETURNING external_id, received_at, parse_result
            """,
            (raw_message_id, user_id),
        ).fetchone()
        if row is None:
            return None

        # ValidationError is a ValueError, so a malformed stored result lands here too.
        workout = ParsedWorkout.model_validate(row["parse_result"])
        if workout.kind == "lift":
            _write_lift(conn, user_id, raw_message_id, row, workout)
        elif workout.kind == "run":
            _write_run(conn, user_id, raw_message_id, row, workout)
        else:
            raise ValueError("only lifts and runs can be confirmed")
    return workout


def _write_lift(
    conn: psycopg.Connection,
    user_id: int,
    raw_message_id: int,
    row: dict,
    workout: ParsedWorkout,
) -> None:
    lift_rows = to_lift_rows(workout)

    exercise_ids = {
        r["name"]: r["id"]
        for r in conn.execute(
            "SELECT id, name FROM exercises WHERE name = ANY(%s)",
            ([lift.exercise for lift in lift_rows],),
        )
    }
    missing = {lift.exercise for lift in lift_rows} - exercise_ids.keys()
    if missing:
        raise ValueError(f"unknown exercises: {sorted(missing)}")

    # occurred_at is when the message arrived; a logged-late workout lands on
    # the wrong day until the parser extracts dates.
    activity_id = conn.execute(
        """
        INSERT INTO activities
            (user_id, type, occurred_at, source, external_id, raw_message_id)
        VALUES (%s, 'lift', %s, 'telegram', %s, %s)
        RETURNING id
        """,
        (user_id, row["received_at"], row["external_id"], raw_message_id),
    ).fetchone()["id"]

    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO lift_sets
                (activity_id, exercise_id, set_index, weight_lb, reps)
            VALUES (%s, %s, %s, %s, %s)
            """,
            [
                (
                    activity_id,
                    exercise_ids[lift.exercise],
                    lift.set_index,
                    lift.weight_lb,
                    lift.reps,
                )
                for lift in lift_rows
            ],
        )


def _write_run(
    conn: psycopg.Connection,
    user_id: int,
    raw_message_id: int,
    row: dict,
    workout: ParsedWorkout,
) -> None:
    assert workout.run is not None  # ParsedWorkout guarantees it for a run
    values = to_run_values(workout.run)
    # insert_run is idempotent on (user, source, external_id); inside this transaction
    # it is a savepoint, so a failure here rolls the status flip back too.
    insert_run(
        conn,
        user_id=user_id,
        occurred_at=row["received_at"],
        source="telegram",
        external_id=row["external_id"],
        raw_message_id=raw_message_id,
        distance_m=values.distance_m,
        duration_s=values.duration_s,
        avg_heart_rate=values.avg_heart_rate,
    )


def cancel_workout(conn: psycopg.Connection, user_id: int, raw_message_id: int) -> bool:
    """Mark a parsed workout rejected. False if there was nothing to cancel."""
    with conn.transaction():
        cur = conn.execute(
            """
            UPDATE raw_messages SET parse_status = 'rejected'
            WHERE id = %s AND user_id = %s AND parse_status = 'parsed'
            """,
            (raw_message_id, user_id),
        )
        return cur.rowcount == 1
