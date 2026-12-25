from decimal import Decimal

import pytest
from pydantic import ValidationError

from tally_chat_logger.parsing import (
    DEFAULT_RUN_UNIT,
    LiftRow,
    ParsedExercise,
    ParsedRun,
    ParsedSet,
    ParsedWorkout,
    format_clock,
    parse_clock,
    to_lift_rows,
    to_run_values,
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


# --- runs ---


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("27:40", 27 * 60 + 40),
        ("0:45", 45),
        ("5:32", 332),
        ("1:05:30", 3930),
        ("12:00:01", 43201),
        (" 27:40 ", 1660),
    ],
)
def test_parse_clock_reads_mm_ss_and_h_mm_ss(text, seconds):
    assert parse_clock(text) == seconds


@pytest.mark.parametrize(
    "text",
    [
        "27",
        "27:60",
        "1:60:00",
        "0:00",
        "00:00:00",
        "27:4",
        "abc",
        "",
        "27:40:10:5",
        "-5:30",
    ],
)
def test_parse_clock_rejects_anything_ambiguous_or_impossible(text):
    with pytest.raises(ValueError):
        parse_clock(text)


@pytest.mark.parametrize(
    ("seconds", "text"), [(1660, "27:40"), (45, "0:45"), (3930, "1:05:30")]
)
def test_format_clock_round_trips(seconds, text):
    assert format_clock(seconds) == text
    assert parse_clock(text) == seconds


def values(**kwargs):
    return to_run_values(ParsedRun(**kwargs))


def test_a_run_with_a_total_time():
    v = values(distance=5, distance_unit="km", time="27:40", avg_heart_rate=152)

    assert (v.distance_m, v.duration_s, v.avg_heart_rate) == (
        Decimal("5000.00"),
        1660,
        152,
    )
    assert (v.display_unit, format_clock(v.pace_seconds)) == ("km", "5:32")


def test_miles_are_converted_exactly_to_metres():
    v = values(distance="3.1", distance_unit="mi", time="28:41")

    assert v.distance_m == Decimal("4988.97")  # 3.1 * 1609.344, rounded to 2 places
    assert v.display_unit == "mi"
    assert v.display_distance == Decimal("3.10")


def test_metres_are_shown_in_kilometres():
    v = values(distance=400, distance_unit="m", time="1:30")

    assert v.distance_m == Decimal("400.00")
    assert (v.display_unit, v.display_distance) == ("km", Decimal("0.40"))


def test_an_unstated_unit_means_the_default_unit():
    assert DEFAULT_RUN_UNIT == "km"
    assert values(distance=10, time="52:10").distance_m == Decimal("10000.00")


def test_pace_becomes_a_duration_in_the_distance_unit():
    km = values(distance=10, distance_unit="km", pace="5:30")
    mi = values(distance="3.1", distance_unit="mi", pace="9:15")

    assert km.duration_s == 3300  # 330 s/km * 10 km
    assert mi.duration_s == 1721  # 555 s/mi * 3.1 mi = 1720.5, rounded half up


def test_a_pace_unit_overrides_the_distance_unit():
    # 5 km at 8:00 per mile is a different run from 5 km at 8:00 per km.
    per_mile = values(distance=5, distance_unit="km", pace="8:00", pace_unit="mi")

    assert per_mile.duration_s == round(480 * 5000 / 1609.344)


def test_a_pace_with_no_unit_follows_the_distance_unit():
    assert values(distance=5, distance_unit="mi", pace="8:00").duration_s == 2400


def test_when_both_time_and_pace_are_given_the_time_wins():
    v = values(distance=5, distance_unit="km", time="25:00", pace="6:00")

    assert v.duration_s == 1500


def test_a_run_needs_a_time_or_a_pace():
    with pytest.raises(ValidationError, match="time or a pace"):
        ParsedRun(distance=5, distance_unit="km")


@pytest.mark.parametrize("bad", [{"time": "27"}, {"pace": "fast"}, {"time": "99:99"}])
def test_an_unreadable_time_or_pace_fails_validation(bad):
    with pytest.raises(ValidationError):
        ParsedRun(distance=5, **bad)


@pytest.mark.parametrize(
    "bad",
    [
        {"distance": 0},
        {"distance": -3},
        {"distance": 1001},
        {"avg_heart_rate": 29},
        {"avg_heart_rate": 251},
    ],
)
def test_run_values_outside_sane_bounds_are_rejected(bad):
    kwargs = {"distance": 5, "time": "27:40", **bad}
    with pytest.raises(ValidationError):
        ParsedRun(**kwargs)


def test_heart_rate_is_optional_and_bounded_inclusively():
    assert values(distance=5, time="27:40").avg_heart_rate is None
    assert values(distance=5, time="27:40", avg_heart_rate=30).avg_heart_rate == 30
    assert values(distance=5, time="27:40", avg_heart_rate=250).avg_heart_rate == 250


def test_a_distance_that_rounds_to_zero_cannot_be_converted():
    run = ParsedRun(distance="0.001", distance_unit="m", time="0:30")

    with pytest.raises(ValueError, match="rounds to zero"):
        to_run_values(run)


def test_a_run_workout_needs_run_details_and_only_a_run_has_them():
    run = ParsedRun(distance=5, time="27:40")

    assert ParsedWorkout(kind="run", run=run).run == run
    with pytest.raises(ValidationError):
        ParsedWorkout(kind="run")
    with pytest.raises(ValidationError):
        ParsedWorkout(kind="other", run=run)
    with pytest.raises(ValidationError):
        ParsedWorkout(
            kind="lift",
            run=run,
            exercises=[
                ParsedExercise(
                    name="squat", raw_name="sq", sets=[ParsedSet(weight=225, reps=5)]
                )
            ],
        )
