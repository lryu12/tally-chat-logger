from decimal import Decimal

import pytest

from tally_chat_logger.parsing import (
    ParsedExercise,
    ParsedRun,
    ParsedSet,
    ParsedWorkout,
)
from tally_chat_logger.replies import (
    add_keyboard,
    confirm_keyboard,
    pick_keyboard,
    reply_for_parse,
    summarize,
)


def workout(*exercises: ParsedExercise, kind="lift") -> ParsedWorkout:
    return ParsedWorkout(kind=kind, exercises=list(exercises))


def exercise(name, *sets, raw_name=None):
    return ParsedExercise(name=name, raw_name=raw_name or name, sets=list(sets))


BENCH = exercise("bench_press", ParsedSet(weight="137.5", reps=5, count=3))


def test_summarize_one_line_per_group_of_sets():
    w = workout(
        exercise(
            "bench_press",
            ParsedSet(weight=135, reps=5),
            ParsedSet(weight="137.5", reps=3, count=2),
        ),
        exercise("squat", ParsedSet(weight=100, unit="kg", reps=5)),
    )

    assert summarize(w).splitlines() == [
        "bench_press — 135 lb × 5",
        "bench_press — 137.5 lb × 3, 2 sets",
        "squat — 100 kg × 5",
    ]


@pytest.mark.parametrize("weight", ["100", "100.0", "1E+2"])
def test_summarize_never_uses_scientific_notation(weight):
    w = workout(exercise("squat", ParsedSet(weight=Decimal(weight), reps=5)))

    assert summarize(w) == "squat — 100 lb × 5"


def test_summarize_falls_back_to_the_typed_name():
    w = workout(exercise(None, ParsedSet(weight=20, reps=10), raw_name="curls"))

    assert summarize(w).startswith("curls —")


def test_keyboard_names_the_row_and_fits_telegrams_limit():
    keyboard = confirm_keyboard(123456789012)

    buttons = keyboard["inline_keyboard"][0]
    assert [b["callback_data"] for b in buttons] == [
        "confirm:123456789012",
        "cancel:123456789012",
    ]
    assert all(len(b["callback_data"].encode()) <= 64 for b in buttons)


def test_resolved_lift_gets_summary_and_buttons():
    text, keyboard = reply_for_parse(7, workout(BENCH))

    assert text == "Log this?\nbench_press — 137.5 lb × 5, 3 sets"
    assert keyboard == confirm_keyboard(7)


def test_new_exercise_offers_to_add_it_under_the_suggested_name():
    new = ParsedExercise(
        name=None,
        raw_name="db bench",
        suggested_name="dumbbell_bench_press",
        sets=[ParsedSet(weight=60, reps=10)],
    )

    text, keyboard = reply_for_parse(7, workout(BENCH, new))

    assert "db bench" in text
    assert "Add as dumbbell_bench_press?" in text
    assert keyboard == add_keyboard(7)


def test_new_exercise_without_a_suggestion_falls_back_to_a_slug_of_what_was_typed():
    w = workout(exercise(None, ParsedSet(weight=20, reps=10), raw_name="Hammer Curls"))

    text, _ = reply_for_parse(7, w)

    assert "Add as hammer_curls?" in text


def test_a_name_that_cannot_be_slugged_gets_no_buttons():
    w = workout(exercise(None, ParsedSet(weight=20, reps=10), raw_name="???"))

    text, keyboard = reply_for_parse(7, w)

    assert "rewording" in text
    assert keyboard is None


def test_ambiguous_exercise_asks_which_one_with_a_button_per_candidate():
    ambiguous = ParsedExercise(
        name=None,
        raw_name="bench",
        candidates=["bench_press", "dumbbell_bench_press"],
        sets=[ParsedSet(weight=155, reps=3, count=3)],
    )

    text, keyboard = reply_for_parse(7, workout(ambiguous))

    assert '"bench"' in text
    assert keyboard == pick_keyboard(7, 0, ["bench_press", "dumbbell_bench_press"])


def test_pick_buttons_carry_indexes_not_names_and_a_cancel():
    keyboard = pick_keyboard(7, 2, ["bench_press", "dumbbell_bench_press"])

    data = [row[0]["callback_data"] for row in keyboard["inline_keyboard"]]
    assert data == ["pick:7:2:0", "pick:7:2:1", "cancel:7"]
    assert all(len(d.encode()) <= 64 for d in data)


def test_ambiguity_is_resolved_before_new_exercises_are_offered():
    ambiguous = ParsedExercise(
        name=None,
        raw_name="bench",
        candidates=["bench_press", "dumbbell_bench_press"],
        sets=[ParsedSet(weight=155, reps=3)],
    )
    new = exercise(None, ParsedSet(weight=20, reps=10), raw_name="curls")

    _, keyboard = reply_for_parse(7, workout(new, ambiguous))

    assert keyboard["inline_keyboard"][0][0]["callback_data"] == "pick:7:1:0"


def test_one_candidate_is_not_ambiguous():
    w = workout(
        ParsedExercise(
            name=None,
            raw_name="bench",
            candidates=["bench_press"],
            sets=[ParsedSet(weight=155, reps=3)],
        )
    )

    _, keyboard = reply_for_parse(7, w)

    assert keyboard == add_keyboard(7)  # treated as new, not a one-button question


def test_other_workout_gets_no_buttons():
    text, keyboard = reply_for_parse(7, ParsedWorkout(kind="other"))

    assert "only log lifts and runs" in text
    assert keyboard is None


def test_failed_parse_asks_to_reword():
    text, keyboard = reply_for_parse(7, None)

    assert "reword" in text
    assert keyboard is None


# --- runs ---


def run_workout(**kwargs):
    return ParsedWorkout(kind="run", run=ParsedRun(**kwargs))


def test_a_run_summary_shows_distance_time_pace_and_heart_rate():
    w = run_workout(distance=5, distance_unit="km", time="27:40", avg_heart_rate=152)

    assert summarize(w) == "Run — 5 km in 27:40 (5:32/km), avg HR 152"


def test_a_run_summary_leaves_out_a_missing_heart_rate():
    w = run_workout(distance="3.1", distance_unit="mi", pace="9:15")

    assert summarize(w) == "Run — 3.1 mi in 28:41 (9:15/mi)"


def test_an_unstated_unit_is_shown_as_the_default_unit():
    assert summarize(run_workout(distance=10, time="52:10")).startswith("Run — 10 km")


def test_a_run_gets_confirm_buttons_straight_away():
    text, keyboard = reply_for_parse(7, run_workout(distance=5, time="27:40"))

    assert text.startswith("Log this?\nRun — 5 km")
    assert keyboard == confirm_keyboard(7)
