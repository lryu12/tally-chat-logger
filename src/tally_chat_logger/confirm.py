"""What happens when the user taps Confirm or Cancel on a parsed workout."""

import psycopg

from tally_chat_logger.parsing import ParsedWorkout, to_lift_rows


def confirm_workout(
    conn: psycopg.Connection, user_id: int, raw_message_id: int
) -> ParsedWorkout | None:
    """Write the parsed workout as an activity with its lift_sets.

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
        if workout.kind != "lift":
            raise ValueError("only lift workouts can be confirmed")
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
    return workout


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
