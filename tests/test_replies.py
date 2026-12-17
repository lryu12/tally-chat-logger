from decimal import Decimal

import pytest

from tally_chat_logger.parsing import ParsedExercise, ParsedSet, ParsedWorkout
from tally_chat_logger.replies import confirm_keyboard, reply_for_parse, summarize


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


def test_unknown_exercise_gets_a_note_and_no_buttons():
    w = workout(BENCH, exercise(None, ParsedSet(weight=20, reps=10), raw_name="curls"))

    text, keyboard = reply_for_parse(7, w)

    assert "curls" in text
    assert keyboard is None


def test_other_workout_gets_no_buttons():
    text, keyboard = reply_for_parse(7, ParsedWorkout(kind="other"))

    assert "doesn't look like a lift" in text
    assert keyboard is None


def test_failed_parse_asks_to_reword():
    text, keyboard = reply_for_parse(7, None)

    assert "reword" in text
    assert keyboard is None
