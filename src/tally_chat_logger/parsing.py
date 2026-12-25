"""The parser's output schema: the JSON the LLM must return, validated before
anything touches the database. The model reports what it read; code does the
arithmetic (kg to lb) and the counting (expanding `count` into rows)."""

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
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


CENTS = Decimal("0.01")  # lift weight and run distance both use numeric(.., 2)
DEFAULT_RUN_UNIT: Literal["km", "mi"] = "km"  # a distance with no unit means this
METERS_PER = {"m": Decimal(1), "km": Decimal(1000), "mi": Decimal("1609.344")}


class ParsedRun(BaseModel):
    """What the model read from a run message. Times stay as written ("27:40") and
    are parsed in code, so the model never does the arithmetic."""

    distance: Decimal = Field(gt=0, le=1000)
    distance_unit: Literal["km", "mi", "m"] | None = None  # None: the message gave none
    time: str | None = None  # total time, "mm:ss" or "h:mm:ss"
    pace: str | None = None  # per km or per mile, "m:ss"
    pace_unit: Literal["km", "mi"] | None = None
    avg_heart_rate: int | None = Field(default=None, ge=30, le=250)

    @model_validator(mode="after")
    def has_a_readable_time_or_pace(self) -> "ParsedRun":
        if self.time is None and self.pace is None:
            raise ValueError("a run needs a time or a pace")
        for text in (self.time, self.pace):
            if text is not None:
                parse_clock(text)  # raises ValueError for anything unreadable
        return self


class ParsedWorkout(BaseModel):
    kind: Literal["lift", "run", "other"]
    exercises: list[ParsedExercise] = []
    run: ParsedRun | None = None

    # Each field can be valid while the whole object is not: an empty exercises
    # list is fine for "other" but meaningless for "lift", and run details belong
    # to a run and nothing else.
    @model_validator(mode="after")
    def shape_matches_kind(self) -> "ParsedWorkout":
        if self.kind == "lift" and not self.exercises:
            raise ValueError("a lift workout needs at least one exercise")
        if self.kind == "run" and self.run is None:
            raise ValueError("a run workout needs run details")
        if self.kind != "run" and self.run is not None:
            raise ValueError("run details only belong to a run")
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


_CLOCK = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})")


def parse_clock(text: str) -> int:
    """Seconds in "mm:ss" or "h:mm:ss"; ValueError for anything else. Strict on
    purpose: a loosely read "27" could be minutes or seconds."""
    match = _CLOCK.fullmatch(text.strip())
    if match is None:
        raise ValueError(f"not a time: {text!r}")
    hours, minutes, seconds = int(match[1] or 0), int(match[2]), int(match[3])
    if seconds >= 60 or (match[1] is not None and minutes >= 60):
        raise ValueError(f"not a time: {text!r}")
    total = hours * 3600 + minutes * 60 + seconds
    if total <= 0:
        raise ValueError(f"not a time: {text!r}")
    return total


def format_clock(seconds: int) -> str:
    """The inverse of parse_clock: 1660 -> "27:40", 3930 -> "1:05:30"."""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


@dataclass(frozen=True)
class RunValues:
    """A run in the units the database stores, plus what the reply shows."""

    distance_m: Decimal
    duration_s: int
    avg_heart_rate: int | None
    display_unit: Literal["km", "mi"]  # the unit to show distance and pace in

    @property
    def display_distance(self) -> Decimal:
        return (self.distance_m / METERS_PER[self.display_unit]).quantize(CENTS)

    @property
    def pace_seconds(self) -> int:
        """Seconds per display unit, rounded to the nearest second."""
        per_unit = self.distance_m / METERS_PER[self.display_unit]
        return int(
            (Decimal(self.duration_s) / per_unit).to_integral_value(ROUND_HALF_UP)
        )


# A kilometre in under 2:30 is faster than any human has run (the 5k record is
# about 2:31/km), and slower than 20:00/km is not running.
MIN_PLAUSIBLE_PACE_S_PER_KM = Decimal(150)
MAX_PLAUSIBLE_PACE_S_PER_KM = Decimal(1200)


def _plausible(seconds_per_km: Decimal) -> bool:
    return MIN_PLAUSIBLE_PACE_S_PER_KM <= seconds_per_km <= MAX_PLAUSIBLE_PACE_S_PER_KM


def to_run_values(run: ParsedRun) -> RunValues:
    """Resolve a parsed run into metres and seconds. An unstated distance unit is
    DEFAULT_RUN_UNIT; a pace with no unit follows the distance's unit.

    The model is unreliable about whether a bare m:ss is a time or a pace ("5k 5:43"
    came back as a 5:43 5k). So when exactly one is given and its reading implies an
    impossible pace, the same number is tried the other way, and used if that one is
    believable. With both given the time wins, since it is what actually happened.
    Raises ValueError when no reading gives a believable run."""
    unit = run.distance_unit or DEFAULT_RUN_UNIT
    distance_m = (run.distance * METERS_PER[unit]).quantize(CENTS)
    if distance_m <= 0:
        raise ValueError("distance rounds to zero")
    display_unit: Literal["km", "mi"] = "mi" if unit == "mi" else "km"
    distance_km = distance_m / 1000

    time_s = parse_clock(run.time) if run.time is not None else None
    pace_s = parse_clock(run.pace) if run.pace is not None else None
    pace_unit = run.pace_unit or display_unit

    def pace_per_km(seconds: int, per: str) -> Decimal:
        return Decimal(seconds) / (METERS_PER[per] / 1000)

    unbelievable = ValueError(
        "that distance and time or pace don't look like a real run"
    )
    if time_s is not None:
        if not _plausible(time_s / distance_km):
            # As a time this is impossible. Try the same number as a pace, unless a
            # real pace was also given (then there is nothing to reinterpret).
            if pace_s is None and _plausible(pace_per_km(time_s, display_unit)):
                time_s, pace_s, pace_unit = None, time_s, display_unit
            else:
                raise unbelievable
    elif pace_s is not None and not _plausible(pace_per_km(pace_s, pace_unit)):
        # As a pace this is impossible. Try it as a total time.
        if _plausible(pace_s / distance_km):
            time_s, pace_s = pace_s, None
        else:
            raise unbelievable

    if time_s is not None:
        duration_s = time_s
    else:
        assert pace_s is not None  # ParsedRun guarantees a time or a pace
        per_unit = distance_m / METERS_PER[pace_unit]
        duration_s = int((pace_s * per_unit).to_integral_value(ROUND_HALF_UP))
        if duration_s <= 0:
            raise ValueError("duration rounds to zero")

    return RunValues(distance_m, duration_s, run.avg_heart_rate, display_unit)
