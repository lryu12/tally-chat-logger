"""The parser's output schema: the JSON the LLM must return, validated before
anything touches the database. The model reports what it read; code does the
arithmetic (kg to lb) and the counting (expanding `count` into rows)."""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ParsedSet(BaseModel):
    """One group of identical sets: `155x5x3` is weight 155, reps 5, count 3."""

    # These mirror the CHECKs on lift_sets, so bad model output fails here with
    # a clear error and not as a CheckViolation at insert time. Decimal, not
    # float, so 137.5 never turns into 137.49999. The weight cap is well under
    # the numeric(6, 2) limit, leaving room for kg to lb.
    weight: Decimal = Field(ge=0, le=1000)
    unit: Literal["lb", "kg"] = "lb"
    reps: int = Field(gt=0)
    count: int = Field(default=1, ge=1, le=20)


class ParsedExercise(BaseModel):
    # The known exercise this is, or None if unresolved. raw_name is what the user
    # typed. An unresolved exercise is either ambiguous (candidates holds two or
    # more known names it could be, e.g. "bench") or new (suggested_name is the
    # model's canonical name for it). Names from the model are checked against the
    # known list before they are stored; see processing._clean_exercises.
    name: str | None
    raw_name: str
    candidates: list[str] = []
    suggested_name: str | None = None
    sets: list[ParsedSet] = Field(min_length=1)

    @property
    def is_ambiguous(self) -> bool:
        return self.name is None and len(self.candidates) >= 2

    @property
    def is_new(self) -> bool:
        return self.name is None and not self.is_ambiguous

    def new_name(self) -> str:
        """The exercises.name to create for a new exercise. The model's suggestion
        is only a hint: it goes through exercise_slug like anything typed by hand."""
        return exercise_slug(self.suggested_name or self.raw_name)


class ParsedWorkout(BaseModel):
    kind: Literal["lift", "other"]
    exercises: list[ParsedExercise] = []

    # Each field can be valid while the whole object is not: an empty exercises
    # list is fine for "other" but meaningless for "lift".
    @model_validator(mode="after")
    def lift_has_exercises(self) -> "ParsedWorkout":
        if self.kind == "lift" and not self.exercises:
            raise ValueError("a lift workout needs at least one exercise")
        return self


@dataclass(frozen=True)
class LiftRow:
    """One row destined for lift_sets."""

    exercise: str
    set_index: int
    weight_lb: Decimal
    reps: int


def exercise_slug(raw_name: str) -> str:
    """The exercises.name for something the user typed: lowercase, runs of anything
    else become one underscore ("Incline DB press!" -> "incline_db_press"). The
    table requires lowercase; the length cap stops junk from becoming a name."""
    slug = re.sub(r"[^a-z0-9]+", "_", raw_name.lower()).strip("_")[:50].strip("_")
    if not slug:
        raise ValueError("cannot make an exercise name from that")
    return slug


KG_TO_LB = Decimal("2.20462")
CENTS = Decimal("0.01")


def to_lift_rows(workout: ParsedWorkout) -> list[LiftRow]:
    """Expand a validated workout into one LiftRow per set."""
    # Unresolved names go through the confirm step first, never guessed here.
    # Checked up front so we never return a partial list.
    for exercise in workout.exercises:
        if exercise.name is None:
            raise ValueError(f"unresolved exercise: {exercise.raw_name!r}")

    rows: list[LiftRow] = []
    for exercise in workout.exercises:
        set_index = 1  # restarts per exercise (UNIQUE in the migration)
        for parsed in exercise.sets:
            weight = parsed.weight * KG_TO_LB if parsed.unit == "kg" else parsed.weight
            weight_lb = weight.quantize(CENTS)  # column is numeric(6, 2)
            for _ in range(parsed.count):
                rows.append(LiftRow(exercise.name, set_index, weight_lb, parsed.reps))
                set_index += 1
    return rows
