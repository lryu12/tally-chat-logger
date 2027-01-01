"""The numbers behind the dashboard and, later, the chat commands (DECISIONS 019).

Pure functions over plain records, so every definition can be tested with hand-made
data. Two fetchers at the bottom load a user's records from Postgres. Nothing here
formats text or knows about HTTP: that is for the callers, so the dashboard and the
bot cannot disagree about what a "PR" or a "week" is.

Time zones: records carry exact moments. A time zone is only needed to decide which
local day or week a moment falls in, so every function that groups takes one.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg

# --- shared helpers ---

HOME_TIMEZONE = ZoneInfo("America/Vancouver")  # the default until a user sets one
WINDOW_WEEKS = 4  # "improvement" compares this many weeks with the same number before


def local_date(moment: datetime, tz: ZoneInfo) -> date:
    return moment.astimezone(tz).date()


def week_start(day: date) -> date:
    """The Monday of the week containing `day`."""
    return day - timedelta(days=day.weekday())


def percent_change(current: float, previous: float) -> float | None:
    """Change from `previous` to `current` as a percentage; None if previous is 0."""
    if previous == 0:
        return None
    return (current - previous) / previous * 100


@dataclass(frozen=True)
class Improvement:
    """A metric over the last WINDOW_WEEKS compared with the same span before it.
    `percent` is positive when things got better (a faster pace, a heavier lift)."""

    current: float
    previous: float
    percent: float


def _windows(now: datetime, weeks: int) -> tuple[datetime, datetime, datetime]:
    """(start of the previous window, start of the current window, now)."""
    span = timedelta(weeks=weeks)
    return now - 2 * span, now - span, now


def _weeks_through(first: date, last: date) -> list[date]:
    """Every Monday from the week of `first` to the week of `last`, gaps included,
    so a chart shows a week with nothing in it as zero and not as a missing point."""
    start, end = week_start(first), week_start(last)
    return [start + timedelta(weeks=i) for i in range(((end - start).days // 7) + 1)]


# --- runs ---

STANDARD_DISTANCES_M = {
    "1 mi": 1609.344,
    "5k": 5000.0,
    "10k": 10000.0,
    "half marathon": 21097.5,
    "marathon": 42195.0,
}
DISTANCE_TOLERANCE = 0.03  # a run within 3% of a distance counts as that distance


@dataclass(frozen=True)
class RunRecord:
    occurred_at: datetime
    distance_m: float
    duration_s: int
    avg_heart_rate: int | None = None

    @property
    def pace_s_per_km(self) -> float:
        return self.duration_s / (self.distance_m / 1000)


@dataclass(frozen=True)
class WeekRuns:
    week_start: date
    runs: int
    distance_m: float
    duration_s: int
    longest_m: float
    avg_heart_rate: float | None

    @property
    def pace_s_per_km(self) -> float | None:
        if self.distance_m == 0:
            return None
        return self.duration_s / (self.distance_m / 1000)


def weekly_runs(
    runs: list[RunRecord], tz: ZoneInfo, through: date | None = None
) -> list[WeekRuns]:
    """One row per Monday-to-Sunday week from the first run to `through` (default:
    the last run), with empty weeks as zeros."""
    if not runs:
        return []
    by_week: dict[date, list[RunRecord]] = {}
    for run in runs:
        by_week.setdefault(week_start(local_date(run.occurred_at, tz)), []).append(run)
    last = through or max(local_date(r.occurred_at, tz) for r in runs)
    first = min(by_week)
    result = []
    for monday in _weeks_through(first, max(last, first)):
        week = by_week.get(monday, [])
        rates = [r.avg_heart_rate for r in week if r.avg_heart_rate is not None]
        result.append(
            WeekRuns(
                week_start=monday,
                runs=len(week),
                distance_m=sum(r.distance_m for r in week),
                duration_s=sum(r.duration_s for r in week),
                longest_m=max((r.distance_m for r in week), default=0.0),
                avg_heart_rate=sum(rates) / len(rates) if rates else None,
            )
        )
    return result


@dataclass(frozen=True)
class DistancePR:
    """The fastest pace among runs of about one standard distance. Only whole runs
    are stored, so a 10k run says nothing about a 5k: a run counts toward a distance
    only if it is within DISTANCE_TOLERANCE of it."""

    label: str
    run: RunRecord

    @property
    def equivalent_time_s(self) -> float:
        """The run's pace held over the exact standard distance."""
        return self.run.pace_s_per_km * STANDARD_DISTANCES_M[self.label] / 1000


def distance_prs(runs: list[RunRecord]) -> list[DistancePR]:
    prs = []
    for label, standard in STANDARD_DISTANCES_M.items():
        close = [
            r
            for r in runs
            if abs(r.distance_m - standard) / standard <= DISTANCE_TOLERANCE
        ]
        if close:
            # Fastest pace wins; on a tie, the earlier run (it set the record first).
            best = min(close, key=lambda r: (r.pace_s_per_km, r.occurred_at))
            prs.append(DistancePR(label, best))
    return prs


def _pace(runs: list[RunRecord]) -> float | None:
    """Distance-weighted pace: total time over total distance, not a mean of paces."""
    distance = sum(r.distance_m for r in runs)
    if distance == 0:
        return None
    return sum(r.duration_s for r in runs) / (distance / 1000)


def window_pace(
    runs: list[RunRecord], now: datetime, weeks: int = WINDOW_WEEKS
) -> float | None:
    """Distance-weighted pace over the last `weeks` weeks, or None with no runs."""
    _, mid, end = _windows(now, weeks)
    return _pace([r for r in runs if mid < r.occurred_at <= end])


def window_heart_rate(
    runs: list[RunRecord], now: datetime, weeks: int = WINDOW_WEEKS
) -> float | None:
    """Mean of the average heart rates logged over the last `weeks` weeks. Runs with
    no heart rate are left out; None if there are none at all."""
    _, mid, end = _windows(now, weeks)
    rates = [
        r.avg_heart_rate
        for r in runs
        if mid < r.occurred_at <= end and r.avg_heart_rate is not None
    ]
    return sum(rates) / len(rates) if rates else None


def pace_improvement(
    runs: list[RunRecord], now: datetime, weeks: int = WINDOW_WEEKS
) -> Improvement | None:
    """Pace over the last `weeks` weeks against the weeks before; positive = faster.
    None if either span has no runs."""
    before, mid, end = _windows(now, weeks)
    previous = _pace([r for r in runs if before < r.occurred_at <= mid])
    current = _pace([r for r in runs if mid < r.occurred_at <= end])
    if previous is None or current is None:
        return None
    return Improvement(current, previous, (previous - current) / previous * 100)


def distance_change(
    runs: list[RunRecord], now: datetime, weeks: int = WINDOW_WEEKS
) -> Improvement | None:
    """Total distance over the last `weeks` weeks against the weeks before; positive =
    more. None if the earlier span has no distance."""
    before, mid, end = _windows(now, weeks)
    previous = sum(r.distance_m for r in runs if before < r.occurred_at <= mid)
    current = sum(r.distance_m for r in runs if mid < r.occurred_at <= end)
    percent = percent_change(current, previous)
    if percent is None:
        return None
    return Improvement(current, previous, percent)


# --- lifts, per exercise ---


@dataclass(frozen=True)
class SetRecord:
    activity_id: int
    occurred_at: datetime
    exercise: str
    set_index: int
    weight_lb: float
    reps: int


def estimated_1rm(weight_lb: float, reps: int) -> float:
    """Epley: weight * (1 + reps / 30). A single is its own one-rep max."""
    return weight_lb if reps == 1 else weight_lb * (1 + reps / 30)


@dataclass(frozen=True)
class LiftSession:
    activity_id: int
    occurred_at: datetime
    sets: int
    total_reps: int
    top_weight_lb: float
    best_e1rm_lb: float
    volume_lb: float  # sum of weight * reps


def lift_sessions(sets: list[SetRecord]) -> dict[str, list[LiftSession]]:
    """Group sets into one session per exercise per workout, oldest first."""
    grouped: dict[tuple[str, int], list[SetRecord]] = {}
    for s in sets:
        grouped.setdefault((s.exercise, s.activity_id), []).append(s)
    result: dict[str, list[LiftSession]] = {}
    for (exercise, activity_id), group in grouped.items():
        result.setdefault(exercise, []).append(
            LiftSession(
                activity_id=activity_id,
                occurred_at=group[0].occurred_at,
                sets=len(group),
                total_reps=sum(s.reps for s in group),
                top_weight_lb=max(s.weight_lb for s in group),
                best_e1rm_lb=max(estimated_1rm(s.weight_lb, s.reps) for s in group),
                volume_lb=sum(s.weight_lb * s.reps for s in group),
            )
        )
    for sessions in result.values():
        sessions.sort(key=lambda s: s.occurred_at)
    return result


@dataclass(frozen=True)
class LiftPR:
    """Best estimated 1RM, and the heaviest set (for bodyweight work at weight 0,
    the set with the most reps). `best_e1rm` is None when every set was bodyweight."""

    best_e1rm: SetRecord | None
    heaviest: SetRecord

    @property
    def e1rm_lb(self) -> float | None:
        if self.best_e1rm is None:
            return None
        return estimated_1rm(self.best_e1rm.weight_lb, self.best_e1rm.reps)


def lift_pr(sets: list[SetRecord]) -> LiftPR | None:
    """PRs for one exercise's sets. Ties go to the earlier set (it set the record)."""
    if not sets:
        return None
    heaviest = min(sets, key=lambda s: (-s.weight_lb, -s.reps, s.occurred_at))
    best = min(
        sets,
        key=lambda s: (-estimated_1rm(s.weight_lb, s.reps), s.occurred_at),
    )
    has_weight = estimated_1rm(best.weight_lb, best.reps) > 0
    return LiftPR(best_e1rm=best if has_weight else None, heaviest=heaviest)


def lift_improvement(
    sets: list[SetRecord], now: datetime, weeks: int = WINDOW_WEEKS
) -> Improvement | None:
    """Best estimated 1RM over the last `weeks` weeks against the weeks before;
    positive = stronger. None if either span has no weighted sets."""
    before, mid, end = _windows(now, weeks)

    def best(low: datetime, high: datetime) -> float | None:
        values = [
            estimated_1rm(s.weight_lb, s.reps)
            for s in sets
            if low < s.occurred_at <= high
        ]
        values = [v for v in values if v > 0]
        return max(values) if values else None

    previous, current = best(before, mid), best(mid, end)
    if previous is None or current is None:
        return None
    return Improvement(current, previous, (current - previous) / previous * 100)


def volume_change(
    sets: list[SetRecord], now: datetime, weeks: int = WINDOW_WEEKS
) -> Improvement | None:
    """Average weekly volume (weight * reps, every exercise together) over the last
    `weeks` weeks against the weeks before; positive = more. The two values are
    weekly averages, so they read as "lb a week". None if the earlier span had none."""
    before, mid, end = _windows(now, weeks)
    previous = sum(s.weight_lb * s.reps for s in sets if before < s.occurred_at <= mid)
    current = sum(s.weight_lb * s.reps for s in sets if mid < s.occurred_at <= end)
    percent = percent_change(current, previous)
    if percent is None:
        return None
    return Improvement(current / weeks, previous / weeks, percent)


def recent_sessions(
    sessions: list[LiftSession], now: datetime, weeks: int = WINDOW_WEEKS
) -> int:
    """How many of one exercise's sessions fall in the last `weeks` weeks."""
    _, mid, end = _windows(now, weeks)
    return sum(1 for s in sessions if mid < s.occurred_at <= end)


def workouts_in_window(
    sets: list[SetRecord], now: datetime, weeks: int = WINDOW_WEEKS
) -> int:
    """Lifting workouts (not exercises) in the last `weeks` weeks."""
    _, mid, end = _windows(now, weeks)
    return len({s.activity_id for s in sets if mid < s.occurred_at <= end})


@dataclass(frozen=True)
class WeekVolume:
    week_start: date
    sessions: int
    volume_lb: float


def weekly_lift_volume(
    sets: list[SetRecord], tz: ZoneInfo, through: date | None = None
) -> list[WeekVolume]:
    """Weekly volume and session count for one exercise, empty weeks as zeros."""
    if not sets:
        return []
    weeks: dict[date, list[SetRecord]] = {}
    for s in sets:
        weeks.setdefault(week_start(local_date(s.occurred_at, tz)), []).append(s)
    last = through or max(local_date(s.occurred_at, tz) for s in sets)
    first = min(weeks)
    return [
        WeekVolume(
            week_start=monday,
            sessions=len({s.activity_id for s in weeks.get(monday, [])}),
            volume_lb=sum(s.weight_lb * s.reps for s in weeks.get(monday, [])),
        )
        for monday in _weeks_through(first, max(last, first))
    ]


def active_dates(
    runs: list[RunRecord], sets: list[SetRecord], tz: ZoneInfo
) -> set[date]:
    """Local days with at least one run or lift: the dots on the dashboard's week strip."""
    return {local_date(r.occurred_at, tz) for r in runs} | {
        local_date(s.occurred_at, tz) for s in sets
    }


# --- loading ---


def fetch_runs(conn: psycopg.Connection, user_id: int) -> list[RunRecord]:
    rows = conn.execute(
        """
        SELECT a.occurred_at, r.distance_m, r.duration_s, r.avg_heart_rate
        FROM activities a JOIN runs r ON r.activity_id = a.id
        WHERE a.user_id = %s
        ORDER BY a.occurred_at
        """,
        (user_id,),
    ).fetchall()
    return [
        RunRecord(
            occurred_at=row["occurred_at"],
            distance_m=float(row["distance_m"]),
            duration_s=row["duration_s"],
            avg_heart_rate=row["avg_heart_rate"],
        )
        for row in rows
    ]


def fetch_lift_sets(conn: psycopg.Connection, user_id: int) -> list[SetRecord]:
    rows = conn.execute(
        """
        SELECT a.id AS activity_id, a.occurred_at, e.name AS exercise,
               s.set_index, s.weight_lb, s.reps
        FROM lift_sets s
        JOIN activities a ON a.id = s.activity_id
        JOIN exercises e ON e.id = s.exercise_id
        WHERE a.user_id = %s
        ORDER BY a.occurred_at, s.set_index
        """,
        (user_id,),
    ).fetchall()
    return [
        SetRecord(
            activity_id=row["activity_id"],
            occurred_at=row["occurred_at"],
            exercise=row["exercise"],
            set_index=row["set_index"],
            weight_lb=float(row["weight_lb"]),
            reps=row["reps"],
        )
        for row in rows
    ]
