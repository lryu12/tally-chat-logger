"""The parser's output schema: the JSON the LLM must return, validated before
anything touches the database. The model reports what it read; code does the
arithmetic (kg to lb) and the counting (expanding `count` into rows)."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


class ParsedSet(BaseModel):
    """One group of identical sets: `155x5x3` is weight 155, reps 5, count 3."""

    # TODO [learning target]: constrain these with pydantic.Field. weight >= 0
    # (bodyweight is 0), reps > 0, count between 1 and a sane cap. These mirror
    # the CHECKs on lift_sets, so bad model output fails here with a clear
    # error and not as a CheckViolation at insert time. Prefer Decimal over float
    # for weight so 137.5 never turns into 137.49999.
    weight: Decimal
    unit: Literal["lb", "kg"] = "lb"
    reps: int
    count: int = 1


class ParsedExercise(BaseModel):
    # None when nothing in the known-exercises list matched; raw_name is what
    # the user typed, so the confirm step can offer to add a new exercise.
    name: str | None
    raw_name: str
    # TODO [learning target]: require at least one set (hint: Field(min_length=...)).
    sets: list[ParsedSet]


class ParsedWorkout(BaseModel):
    kind: Literal["lift", "other"]
    exercises: list[ParsedExercise] = []

    # TODO [learning target]: a model_validator(mode="after") that rejects
    # kind == "lift" with no exercises. Why validate the combination and not just
    # each field? Each field can be fine while the whole object is not.


@dataclass(frozen=True)
class LiftRow:
    """One row destined for lift_sets."""

    exercise: str
    set_index: int
    weight_lb: Decimal
    reps: int


def to_lift_rows(workout: ParsedWorkout) -> list[LiftRow]:
    """Expand a validated workout into one LiftRow per set."""
    # TODO [learning target]: for each exercise, walk its sets and emit `count`
    # rows per ParsedSet. set_index starts at 1 and restarts for every exercise
    # (UNIQUE (activity_id, exercise_id, set_index) in the migration).
    # TODO [learning target]: convert kg to lb (1 kg = 2.20462 lb) and round to
    # 2 places with Decimal.quantize, since the column is numeric(6, 2).
    # TODO [learning target]: raise ValueError if an exercise has name None.
    # Those are resolved in the confirm step first, never guessed here.
    raise NotImplementedError
