"""The dashboard's data API: JSON over the stats layer, behind the login.

Each endpoint is a thin layer over tally_chat_logger.stats, so the dashboard and the
future chat commands share one definition of every number. Response models fix the
shape of what leaves the server, and a number that cannot be calculated is null,
never NaN.
"""

from datetime import date, datetime, timedelta
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from tally_chat_logger import stats
from tally_chat_logger.dashboard import CurrentUser, current_user
from tally_chat_logger.deps import get_conn, get_now

router = APIRouter(prefix="/api")

# Placeholders until a person can set their own goals.
WEEKLY_GOALS = {"runs": 4, "lifts": 3, "distance_km": 40}
_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

Weeks = Annotated[int, Query(ge=1, le=104, description="How many weeks back to return")]


# --- shapes ---


class ImprovementOut(BaseModel):
    current: float
    previous: float
    percent: float  # positive is better: faster, stronger, or more distance


class WeekRunsOut(BaseModel):
    week_start: date
    runs: int
    distance_m: float
    duration_s: int
    longest_m: float
    pace_s_per_km: float | None
    avg_heart_rate: float | None


class DistancePROut(BaseModel):
    distance: str
    run_date: date
    distance_m: float
    duration_s: int
    pace_s_per_km: float
    equivalent_time_s: float  # the run's pace held over the exact standard distance


class RunsOut(BaseModel):
    weeks: list[WeekRunsOut]
    prs: list[DistancePROut]
    pace_improvement: ImprovementOut | None
    distance_change: ImprovementOut | None


class SetOut(BaseModel):
    date: date
    weight_lb: float
    reps: int


class LiftSessionOut(BaseModel):
    date: date
    sets: int
    total_reps: int
    top_weight_lb: float
    best_e1rm_lb: float
    volume_lb: float


class WeekVolumeOut(BaseModel):
    week_start: date
    sessions: int
    volume_lb: float


class LiftPROut(BaseModel):
    best_e1rm_lb: float | None  # None for bodyweight-only work
    best_e1rm_set: SetOut | None
    heaviest: SetOut


class LiftOut(BaseModel):
    exercise: str
    sessions: list[LiftSessionOut]
    weekly: list[WeekVolumeOut]
    pr: LiftPROut
    improvement: ImprovementOut | None


class LiftSummaryOut(BaseModel):
    exercise: str
    sessions: int
    last_session: date
    latest_e1rm_lb: float
    best_e1rm_lb: float
    improvement_percent: float | None


class DayOut(BaseModel):
    date: date
    weekday: str
    run: bool
    lift: bool


class GoalOut(BaseModel):
    done: float
    goal: float


class OverviewOut(BaseModel):
    today: date
    week_start: date
    days: list[DayOut]
    goals: dict[str, GoalOut]
    weekly_runs: int
    weekly_distance_m: float
    weekly_lift_workouts: int
    weekly_lift_volume_lb: float
    avg_pace_s_per_km: float | None  # over the last 4 weeks
    avg_heart_rate: float | None  # over the last 4 weeks
    pace_improvement: ImprovementOut | None
    pr_5k: DistancePROut | None


# --- conversions ---


def _improvement(value: stats.Improvement | None) -> ImprovementOut | None:
    if value is None:
        return None
    return ImprovementOut(
        current=value.current, previous=value.previous, percent=value.percent
    )


def _distance_pr(pr: stats.DistancePR, user: CurrentUser) -> DistancePROut:
    return DistancePROut(
        distance=pr.label,
        run_date=stats.local_date(pr.run.occurred_at, user.timezone),
        distance_m=pr.run.distance_m,
        duration_s=pr.run.duration_s,
        pace_s_per_km=pr.run.pace_s_per_km,
        equivalent_time_s=pr.equivalent_time_s,
    )


def _set(record: stats.SetRecord, user: CurrentUser) -> SetOut:
    return SetOut(
        date=stats.local_date(record.occurred_at, user.timezone),
        weight_lb=record.weight_lb,
        reps=record.reps,
    )


# --- endpoints ---


@router.get("/overview", response_model=OverviewOut)
def overview(
    user: Annotated[CurrentUser, Depends(current_user)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    now: Annotated[datetime, Depends(get_now)],
) -> OverviewOut:
    tz = user.timezone
    today = stats.local_date(now, tz)
    monday = stats.week_start(today)
    runs = stats.fetch_runs(conn, user.id)
    sets = stats.fetch_lift_sets(conn, user.id)

    def this_week(moment: datetime) -> bool:
        return stats.week_start(stats.local_date(moment, tz)) == monday

    run_days = {stats.local_date(r.occurred_at, tz) for r in runs}
    lift_days = {stats.local_date(s.occurred_at, tz) for s in sets}
    days = []
    for i in range(7):
        day = monday + timedelta(days=i)
        days.append(
            DayOut(
                date=day,
                weekday=_WEEKDAYS[day.weekday()],
                run=day in run_days,
                lift=day in lift_days,
            )
        )

    week_runs = [r for r in runs if this_week(r.occurred_at)]
    week_sets = [s for s in sets if this_week(s.occurred_at)]
    distance_m = sum(r.distance_m for r in week_runs)
    lift_workouts = len({s.activity_id for s in week_sets})
    pr_5k = next((p for p in stats.distance_prs(runs) if p.label == "5k"), None)

    return OverviewOut(
        today=today,
        week_start=monday,
        days=days,
        goals={
            "runs": GoalOut(done=len(week_runs), goal=WEEKLY_GOALS["runs"]),
            "lifts": GoalOut(done=lift_workouts, goal=WEEKLY_GOALS["lifts"]),
            "distance_km": GoalOut(
                done=distance_m / 1000, goal=WEEKLY_GOALS["distance_km"]
            ),
        },
        weekly_runs=len(week_runs),
        weekly_distance_m=distance_m,
        weekly_lift_workouts=lift_workouts,
        weekly_lift_volume_lb=sum(s.weight_lb * s.reps for s in week_sets),
        avg_pace_s_per_km=stats.window_pace(runs, now),
        avg_heart_rate=stats.window_heart_rate(runs, now),
        pace_improvement=_improvement(stats.pace_improvement(runs, now)),
        pr_5k=_distance_pr(pr_5k, user) if pr_5k else None,
    )


@router.get("/runs", response_model=RunsOut)
def runs(
    user: Annotated[CurrentUser, Depends(current_user)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    now: Annotated[datetime, Depends(get_now)],
    weeks: Weeks = 12,
) -> RunsOut:
    records = stats.fetch_runs(conn, user.id)
    today = stats.local_date(now, user.timezone)
    series = stats.weekly_runs(records, user.timezone, through=today)[-weeks:]
    return RunsOut(
        weeks=[
            WeekRunsOut(
                week_start=w.week_start,
                runs=w.runs,
                distance_m=w.distance_m,
                duration_s=w.duration_s,
                longest_m=w.longest_m,
                pace_s_per_km=w.pace_s_per_km,
                avg_heart_rate=w.avg_heart_rate,
            )
            for w in series
        ],
        prs=[_distance_pr(p, user) for p in stats.distance_prs(records)],
        pace_improvement=_improvement(stats.pace_improvement(records, now)),
        distance_change=_improvement(stats.distance_change(records, now)),
    )


@router.get("/lifts", response_model=list[LiftSummaryOut])
def lifts(
    user: Annotated[CurrentUser, Depends(current_user)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    now: Annotated[datetime, Depends(get_now)],
) -> list[LiftSummaryOut]:
    sets = stats.fetch_lift_sets(conn, user.id)
    summaries = []
    for exercise, sessions in stats.lift_sessions(sets).items():
        own = [s for s in sets if s.exercise == exercise]
        improvement = stats.lift_improvement(own, now)
        summaries.append(
            LiftSummaryOut(
                exercise=exercise,
                sessions=len(sessions),
                last_session=stats.local_date(sessions[-1].occurred_at, user.timezone),
                latest_e1rm_lb=sessions[-1].best_e1rm_lb,
                best_e1rm_lb=max(s.best_e1rm_lb for s in sessions),
                improvement_percent=improvement.percent if improvement else None,
            )
        )
    # Most recently trained first: the dashboard's cards lead with what you did lately.
    return sorted(summaries, key=lambda s: s.last_session, reverse=True)


@router.get("/lifts/{exercise}", response_model=LiftOut)
def lift(
    exercise: str,
    user: Annotated[CurrentUser, Depends(current_user)],
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    now: Annotated[datetime, Depends(get_now)],
    weeks: Weeks = 26,
) -> LiftOut:
    sets = [s for s in stats.fetch_lift_sets(conn, user.id) if s.exercise == exercise]
    if not sets:
        # Also what another user's exercise looks like: no way to tell them apart.
        raise HTTPException(status_code=404, detail="No such exercise")
    since = now - timedelta(weeks=weeks)
    today = stats.local_date(now, user.timezone)
    pr = stats.lift_pr(sets)
    assert pr is not None  # sets is not empty
    return LiftOut(
        exercise=exercise,
        sessions=[
            LiftSessionOut(
                date=stats.local_date(s.occurred_at, user.timezone),
                sets=s.sets,
                total_reps=s.total_reps,
                top_weight_lb=s.top_weight_lb,
                best_e1rm_lb=s.best_e1rm_lb,
                volume_lb=s.volume_lb,
            )
            for s in stats.lift_sessions(sets)[exercise]
            if s.occurred_at >= since
        ],
        weekly=[
            WeekVolumeOut(
                week_start=w.week_start, sessions=w.sessions, volume_lb=w.volume_lb
            )
            for w in stats.weekly_lift_volume(sets, user.timezone, through=today)[
                -weeks:
            ]
        ],
        pr=LiftPROut(
            best_e1rm_lb=pr.e1rm_lb,
            best_e1rm_set=_set(pr.best_e1rm, user) if pr.best_e1rm else None,
            heaviest=_set(pr.heaviest, user),
        ),
        improvement=_improvement(stats.lift_improvement(sets, now)),
    )
