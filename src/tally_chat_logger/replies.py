"""What the bot says back about a parse. Pure functions: no I/O, easy to test."""

from tally_chat_logger.parsing import ParsedSet, ParsedWorkout


def _number(value) -> str:
    # normalize() alone prints Decimal("100") as "1E+2"; format "f" avoids that.
    return format(value.normalize(), "f")


def _line(name: str, parsed: ParsedSet) -> str:
    sets = f", {parsed.count} sets" if parsed.count > 1 else ""
    return f"{name} — {_number(parsed.weight)} {parsed.unit} × {parsed.reps}{sets}"


def summarize(workout: ParsedWorkout) -> str:
    """One line per group of identical sets, for the confirm message."""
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


def reply_for_parse(
    raw_message_id: int, workout: ParsedWorkout | None
) -> tuple[str, dict | None]:
    """The (text, keyboard) to send after a parse. `workout` is None if it failed."""
    if workout is None:
        return "Couldn't parse that message. Try rewording it.", None
    if workout.kind == "other":
        return "That doesn't look like a lift, so I didn't log it.", None

    unknown = [e.raw_name for e in workout.exercises if e.name is None]
    if unknown:
        # The Add-exercise flow comes later; for now just say what's missing.
        return (
            f"I don't recognise: {', '.join(unknown)}. Add it to your exercises first.",
            None,
        )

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
