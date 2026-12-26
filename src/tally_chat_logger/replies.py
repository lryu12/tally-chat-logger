"""What the bot says back about a parse. Pure functions: no I/O, easy to test."""

from tally_chat_logger.parsing import (
    ParsedRun,
    ParsedSet,
    ParsedWorkout,
    format_clock,
    to_run_values,
)


def _number(value) -> str:
    # normalize() alone prints Decimal("100") as "1E+2"; format "f" avoids that.
    return format(value.normalize(), "f")


def _line(name: str, parsed: ParsedSet) -> str:
    sets = f", {parsed.count} sets" if parsed.count > 1 else ""
    return f"{name} — {_number(parsed.weight)} {parsed.unit} × {parsed.reps}{sets}"


def _run_line(run: ParsedRun) -> str:
    values = to_run_values(run)
    unit = values.display_unit
    distance = format(values.display_distance.normalize(), "f")
    heart = f", avg HR {values.avg_heart_rate}" if values.avg_heart_rate else ""
    return (
        f"Run — {distance} {unit} in {format_clock(values.duration_s)} "
        f"({format_clock(values.pace_seconds)}/{unit}){heart}"
    )


def summarize(workout: ParsedWorkout) -> str:
    """One line per group of identical sets (or the run), for the confirm message."""
    if workout.kind == "run":
        assert workout.run is not None  # ParsedWorkout guarantees it
        return _run_line(workout.run)
    return "\n".join(
        _line(exercise.name or exercise.raw_name, parsed)
        for exercise in workout.exercises
        for parsed in exercise.sets
    )


def confirm_keyboard(raw_message_id: int) -> dict:
    """Inline keyboard. The data names the row; the server loads the workout from
    it, so nothing the client sends is trusted as workout data."""
    return {
        "inline_keyboard": [
            [
                {"text": "Confirm", "callback_data": f"confirm:{raw_message_id}"},
                {"text": "Cancel", "callback_data": f"cancel:{raw_message_id}"},
            ]
        ]
    }


def add_keyboard(raw_message_id: int) -> dict:
    """Offer to create the exercises the parser couldn't match."""
    return {
        "inline_keyboard": [
            [
                {"text": "Add", "callback_data": f"add:{raw_message_id}"},
                {"text": "Cancel", "callback_data": f"cancel:{raw_message_id}"},
            ]
        ]
    }


def pick_keyboard(
    raw_message_id: int, exercise_index: int, candidates: list[str]
) -> dict:
    """One button per candidate. The data holds indexes into the stored row, so the
    server reads the chosen name itself."""
    rows = [
        [
            {
                "text": name,
                "callback_data": f"pick:{raw_message_id}:{exercise_index}:{i}",
            }
        ]
        for i, name in enumerate(candidates)
    ]
    rows.append([{"text": "Cancel", "callback_data": f"cancel:{raw_message_id}"}])
    return {"inline_keyboard": rows}


def reply_for_parse(
    raw_message_id: int, workout: ParsedWorkout | None
) -> tuple[str, dict | None]:
    """The (text, keyboard) to send after a parse, or after each step that resolves
    part of one. `workout` is None if the parse failed. Ambiguous exercises come
    first, then new ones; Confirm only appears once every name is resolved."""
    if workout is None:
        return "Couldn't parse that message. Try rewording it.", None
    if workout.kind == "other":
        return "I only log lifts and runs, one per message, so I didn't log that.", None
    if workout.kind == "run":
        return f"Log this?\n{summarize(workout)}", confirm_keyboard(raw_message_id)

    for index, exercise in enumerate(workout.exercises):
        if exercise.is_ambiguous:
            text = f'Which one is "{exercise.raw_name}"?\n\n{summarize(workout)}'
            return text, pick_keyboard(raw_message_id, index, exercise.candidates)

    new = [e for e in workout.exercises if e.is_new]
    if new:
        typed = ", ".join(e.raw_name for e in new)
        try:
            names = ", ".join(e.new_name() for e in new)
        except ValueError:  # e.g. the "name" was only punctuation
            return f"I don't recognise: {typed}. Try rewording it.", None
        text = f"I don't recognise: {typed}.\nAdd as {names}?\n\n{summarize(workout)}"
        return text, add_keyboard(raw_message_id)

    return f"Log this?\n{summarize(workout)}", confirm_keyboard(raw_message_id)


def confirmed_text(workout: ParsedWorkout) -> str:
    return f"Logged ✓\n{summarize(workout)}"


CANCELLED_TEXT = "Cancelled"
ALREADY_HANDLED_TEXT = "Already handled"
SAVE_FAILED_TEXT = "Couldn't save that. Try sending it again."
UNAVAILABLE_TEXT = (
    "I can't read messages right now, so I couldn't log that. "
    "It's saved; send it again in a bit."
)

DASHBOARD_LINK_TEXT = (
    "Your dashboard link. It works once and expires in 5 minutes:\n{url}"
)
DASHBOARD_UNAVAILABLE_TEXT = "The dashboard isn't set up yet, so I can't make a link."
