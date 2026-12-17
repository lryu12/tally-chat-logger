from decimal import Decimal

import pytest
from pydantic import ValidationError

from tally_chat_logger.parsing import (
    LiftRow,
    ParsedExercise,
    ParsedSet,
    ParsedWorkout,
    to_lift_rows,
)


def exercise(name: str | None, *sets: ParsedSet) -> ParsedExercise:
    return ParsedExercise(name=name, raw_name=name or "mystery", sets=list(sets))


def lift(*exercises: ParsedExercise) -> ParsedWorkout:
    return ParsedWorkout(kind="lift", exercises=list(exercises))


# --- schema validation ---


@pytest.mark.parametrize(
    "kwargs",
    [
        {"weight": -1, "reps": 5},
        {"weight": 1001, "reps": 5},
        {"weight": 135, "reps": 0},
        {"weight": 135, "reps": -3},
        {"weight": 135, "reps": 5, "count": 0},
        {"weight": 135, "reps": 5, "count": 21},
        {"weight": 135, "reps": 5, "unit": "stone"},
    ],
)
def test_parsed_set_rejects_bad_values(kwargs):
    with pytest.raises(ValidationError):
        ParsedSet(**kwargs)


def test_parsed_set_accepts_boundaries():
    ParsedSet(weight=0, reps=1)  # bodyweight
    ParsedSet(weight=1000, reps=1, count=20)


def test_parsed_set_keeps_decimal_precision():
    # Parsed from a JSON string, so there's no float rounding on the way in.
    s = ParsedSet.model_validate_json('{"weight": 137.5, "reps": 5}')
    assert s.weight == Decimal("137.5")


def test_exercise_requires_at_least_one_set():
    with pytest.raises(ValidationError):
        ParsedExercise(name="bench", raw_name="bench", sets=[])


def test_lift_requires_exercises():
    with pytest.raises(ValidationError):
        ParsedWorkout(kind="lift")


def test_other_may_have_no_exercises():
    assert ParsedWorkout(kind="other").exercises == []


# --- to_lift_rows ---


def test_count_expands_into_rows():
    rows = to_lift_rows(lift(exercise("bench", ParsedSet(weight=155, reps=5, count=3))))

    assert rows == [LiftRow("bench", i, Decimal("155.00"), 5) for i in (1, 2, 3)]


def test_set_index_continues_across_groups_and_restarts_per_exercise():
    rows = to_lift_rows(
        lift(
            exercise(
                "bench",
                ParsedSet(weight=135, reps=5, count=2),
                ParsedSet(weight=155, reps=3),
            ),
            exercise("squat", ParsedSet(weight=225, reps=5)),
        )
    )

    assert [(r.exercise, r.set_index) for r in rows] == [
        ("bench", 1),
        ("bench", 2),
        ("bench", 3),
        ("squat", 1),
    ]


def test_kg_converted_and_rounded_to_two_places():
    rows = to_lift_rows(
        lift(exercise("bench", ParsedSet(weight=100, unit="kg", reps=3)))
    )

    assert rows[0].weight_lb == Decimal("220.46")  # 100 * 2.20462 = 220.462


def test_lb_passes_through_with_two_places():
    rows = to_lift_rows(lift(exercise("bench", ParsedSet(weight=137.5, reps=5))))

    assert rows[0].weight_lb == Decimal("137.50")


def test_unresolved_exercise_raises_before_returning_any_rows():
    workout = lift(
        exercise("bench", ParsedSet(weight=135, reps=5)),
        exercise(None, ParsedSet(weight=50, reps=10)),
    )

    with pytest.raises(ValueError, match="mystery"):
        to_lift_rows(workout)


def test_other_workout_yields_no_rows():
    assert to_lift_rows(ParsedWorkout(kind="other")) == []
