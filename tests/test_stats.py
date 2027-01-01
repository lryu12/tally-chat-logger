from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tally_chat_logger.activities import insert_run
from tally_chat_logger.stats import (
    DistancePR,
    RunRecord,
    SetRecord,
    active_dates,
    distance_change,
    distance_prs,
    estimated_1rm,
    fetch_lift_sets,
    fetch_runs,
    lift_improvement,
    lift_pr,
    lift_sessions,
    local_date,
    pace_improvement,
    percent_change,
    recent_sessions,
    volume_change,
    week_start,
    weekly_lift_volume,
    weekly_runs,
    window_heart_rate,
    window_pace,
    workouts_in_window,
)

VAN = ZoneInfo("America/Vancouver")  # UTC-8 in winter
SEOUL = ZoneInfo("Asia/Seoul")  # UTC+9
# 2026-12-21 is a Monday, 12-27 a Sunday, 12-28 the next Monday.
MON = date(2026, 12, 21)


def at(day, hour=12, minute=0, tz=UTC):
    return datetime(2026, 12, day, hour, minute, tzinfo=tz)


def run(when, km, minutes, hr=None):
    return RunRecord(when, km * 1000, round(minutes * 60), hr)


def lift(activity_id, when, exercise, weight, reps, index=1):
    return SetRecord(activity_id, when, exercise, index, weight, reps)


# --- helpers ---


def test_the_week_starts_on_monday():
    assert week_start(date(2026, 12, 21)) == MON  # a Monday is its own week start
    assert week_start(date(2026, 12, 27)) == MON  # Sunday belongs to the week before
    assert week_start(date(2026, 12, 28)) == date(2026, 12, 28)


def test_the_same_moment_is_a_different_day_in_a_different_zone():
    moment = at(28, 3, 0)  # Monday 03:00 UTC

    assert local_date(moment, UTC) == date(2026, 12, 28)
    assert local_date(moment, VAN) == date(2026, 12, 27)  # still Sunday evening
    assert local_date(moment, SEOUL) == date(2026, 12, 28)


def test_percent_change():
    assert percent_change(110, 100) == pytest.approx(10)
    assert percent_change(90, 100) == pytest.approx(-10)
    assert percent_change(5, 0) is None


# --- runs: weeks ---


def test_a_run_has_a_pace_per_km():
    assert run(at(1), 5, 27 + 40 / 60).pace_s_per_km == pytest.approx(332)


def test_no_runs_means_no_weeks():
    assert weekly_runs([], VAN) == []


def test_runs_are_grouped_into_monday_to_sunday_weeks_in_the_given_zone():
    sunday_night = run(at(28, 3, 0), 5, 25)  # Sunday 19:00 in Vancouver
    runs = [run(at(22), 5, 25), sunday_night, run(at(29), 10, 55)]

    in_vancouver = weekly_runs(runs, VAN)
    in_utc = weekly_runs(runs, UTC)

    assert [(w.week_start, w.runs) for w in in_vancouver] == [
        (MON, 2),
        (date(2026, 12, 28), 1),
    ]
    # In UTC the Sunday-night run slips into the following week.
    assert [(w.week_start, w.runs) for w in in_utc] == [
        (MON, 1),
        (date(2026, 12, 28), 2),
    ]


def test_weeks_with_no_runs_are_zeros_not_gaps():
    runs = [run(at(22), 5, 25), run(at(23, 12) + timedelta(days=14), 5, 25)]

    weeks = weekly_runs(runs, UTC)

    assert [w.week_start for w in weeks] == [
        MON,
        MON + timedelta(weeks=1),
        MON + timedelta(weeks=2),
    ]
    empty = weeks[1]
    assert (empty.runs, empty.distance_m, empty.duration_s, empty.longest_m) == (
        0,
        0,
        0,
        0,
    )
    assert empty.pace_s_per_km is None
    assert empty.avg_heart_rate is None


def test_weekly_runs_can_extend_to_today():
    weeks = weekly_runs([run(at(22), 5, 25)], UTC, through=date(2027, 1, 6))

    assert [w.week_start for w in weeks][-1] == date(2027, 1, 4)
    assert weeks[-1].runs == 0


def test_a_weeks_totals_longest_pace_and_heart_rate():
    runs = [
        run(at(21), 5, 25, hr=150),
        run(at(23), 10, 55, hr=160),
        run(at(25), 3, 18),  # no heart rate: left out of the average
    ]

    [week] = weekly_runs(runs, UTC)

    assert week.runs == 3
    assert week.distance_m == 18000
    assert week.duration_s == (25 + 55 + 18) * 60
    assert week.longest_m == 10000
    assert week.avg_heart_rate == pytest.approx(155)
    assert week.pace_s_per_km == pytest.approx(98 * 60 / 18)


# --- runs: PRs ---


def pr_for(runs, label):
    return next((p for p in distance_prs(runs) if p.label == label), None)


def test_the_5k_pr_is_the_fastest_pace_among_runs_near_5k():
    slow, fast = run(at(1), 5, 28), run(at(8), 5, 24)

    pr = pr_for([slow, fast], "5k")

    assert pr.run == fast
    assert pr.equivalent_time_s == pytest.approx(24 * 60)


def test_a_run_counts_toward_a_distance_only_within_three_percent():
    inside = run(at(1), 5.15, 26)  # +3.0%
    outside = run(at(2), 5.16, 20)  # +3.2%, faster but not a 5k

    assert pr_for([inside, outside], "5k").run == inside


def test_a_longer_run_does_not_give_a_shorter_distance_a_pr():
    assert pr_for([run(at(1), 10, 45)], "5k") is None
    assert pr_for([run(at(1), 10, 45)], "10k") is not None


def test_pace_not_raw_time_decides_within_a_distance():
    # 4.9 km in 24:00 is a shorter run, so its time is lower, but 5 km in 24:30 is faster.
    shorter, truer = run(at(1), 4.9, 24), run(at(2), 5.0, 24.5)

    assert (
        pr_for([shorter, truer], "5k").run == shorter
    )  # 4:54/km beats 4:54.0 vs 4:53.9
    assert shorter.pace_s_per_km == pytest.approx(293.88, abs=0.01)


def test_a_tie_goes_to_the_earlier_run():
    first, later = run(at(1), 5, 25), run(at(9), 5, 25)

    assert pr_for([later, first], "5k").run == first


def test_each_standard_distance_has_its_own_pr_and_missing_ones_are_left_out():
    runs = [run(at(1), 1.609, 7), run(at(2), 5, 25), run(at(3), 21.1, 110)]

    assert [p.label for p in distance_prs(runs)] == ["1 mi", "5k", "half marathon"]
    assert distance_prs([]) == []


def test_distance_pr_is_a_frozen_record():
    pr = distance_prs([run(at(1), 5, 25)])[0]

    assert isinstance(pr, DistancePR)
    with pytest.raises(AttributeError):
        pr.label = "10k"


# --- runs: improvement ---

NOW = at(28)


def ago(days):
    """A moment `days` before NOW. The current window is the last 28 days and the
    previous one is the 28 before that, so ago(7) is current and ago(42) is previous."""
    return NOW - timedelta(days=days)


def test_faster_recent_pace_is_a_positive_improvement():
    runs = [run(ago(42), 5, 30), run(ago(7), 5, 27)]  # 6:00/km, then 5:24/km

    result = pace_improvement(runs, NOW)

    assert result.previous == pytest.approx(360)
    assert result.current == pytest.approx(324)
    assert result.percent == pytest.approx(10)


def test_slower_recent_pace_is_negative():
    runs = [run(ago(42), 5, 25), run(ago(7), 5, 30)]

    assert pace_improvement(runs, NOW).percent == pytest.approx(-20)


def test_pace_is_weighted_by_distance_not_averaged_per_run():
    # Previous window: 1 km in 4:00 and 9 km in 54:00 -> 58 min over 10 km (5:48/km).
    # A plain mean of the two paces would be 5:00/km.
    runs = [run(ago(45), 1, 4), run(ago(44), 9, 54), run(ago(7), 10, 50)]

    result = pace_improvement(runs, NOW)

    assert result.previous == pytest.approx(58 * 60 / 10)
    assert result.current == pytest.approx(300)


def test_improvement_needs_runs_in_both_windows():
    assert pace_improvement([run(ago(7), 5, 25)], NOW) is None  # nothing before
    assert pace_improvement([run(ago(42), 5, 25)], NOW) is None  # nothing since
    assert pace_improvement([], NOW) is None


def test_two_runs_in_the_same_window_are_not_an_improvement():
    # Dec 2 and Dec 20 both fall in the last 28 days, so there is no earlier window.
    assert pace_improvement([run(at(2), 5, 30), run(at(20), 5, 27)], NOW) is None


def test_a_run_exactly_on_a_window_edge_belongs_to_the_earlier_window():
    edge = NOW - timedelta(weeks=4)
    runs = [run(edge, 5, 30), run(NOW, 5, 25)]  # the edge closes the previous window

    result = pace_improvement(runs, NOW)

    assert result.previous == pytest.approx(360)
    assert result.current == pytest.approx(300)


def test_runs_older_than_both_windows_are_ignored():
    runs = [run(ago(80), 5, 20), run(ago(42), 5, 30), run(ago(7), 5, 27)]

    assert pace_improvement(runs, NOW).previous == pytest.approx(360)


def test_runs_after_now_are_ignored():
    runs = [
        run(ago(42), 5, 30),
        run(ago(7), 5, 27),
        run(NOW + timedelta(days=1), 5, 10),
    ]

    assert pace_improvement(runs, NOW).current == pytest.approx(324)


def test_distance_change():
    runs = [run(ago(42), 10, 50), run(ago(7), 15, 75)]

    result = distance_change(runs, NOW)

    assert (result.previous, result.current) == (10000, 15000)
    assert result.percent == pytest.approx(50)
    assert distance_change([run(ago(7), 5, 25)], NOW) is None  # nothing before


# --- lifts ---


def test_estimated_1rm_uses_epley_and_a_single_is_itself():
    assert estimated_1rm(225, 1) == 225
    assert estimated_1rm(100, 5) == pytest.approx(100 * (1 + 5 / 30))
    assert estimated_1rm(0, 10) == 0


def test_sets_become_one_session_per_exercise_per_workout():
    sets = [
        lift(1, at(2), "bench_press", 135, 5, 1),
        lift(1, at(2), "bench_press", 155, 3, 2),
        lift(1, at(2), "squat", 225, 5, 1),
        lift(2, at(9), "bench_press", 140, 5, 1),
    ]

    sessions = lift_sessions(sets)

    assert sorted(sessions) == ["bench_press", "squat"]
    first, second = sessions["bench_press"]
    assert (first.activity_id, first.sets, first.total_reps) == (1, 2, 8)
    assert first.top_weight_lb == 155
    assert first.volume_lb == 135 * 5 + 155 * 3
    assert first.best_e1rm_lb == pytest.approx(
        max(estimated_1rm(135, 5), estimated_1rm(155, 3))
    )
    assert second.activity_id == 2
    assert len(sessions["squat"]) == 1


def test_sessions_are_ordered_oldest_first():
    sets = [lift(2, at(9), "squat", 225, 5), lift(1, at(2), "squat", 215, 5)]

    assert [s.activity_id for s in lift_sessions(sets)["squat"]] == [1, 2]


def test_the_best_e1rm_and_the_heaviest_set_can_be_different_sets():
    heavy_single = lift(1, at(2), "bench_press", 225, 1)  # e1rm 225
    volume_set = lift(2, at(9), "bench_press", 185, 8)  # e1rm 234.3

    pr = lift_pr([heavy_single, volume_set])

    assert pr.best_e1rm == volume_set
    assert pr.e1rm_lb == pytest.approx(185 * (1 + 8 / 30))
    assert pr.heaviest == heavy_single


def test_lift_pr_ties_go_to_the_earlier_set_and_then_more_reps():
    early, late = lift(1, at(2), "squat", 225, 5), lift(2, at(9), "squat", 225, 5)
    more_reps = lift(3, at(16), "squat", 225, 6)

    assert lift_pr([late, early]).heaviest == early
    assert lift_pr([early, more_reps]).heaviest == more_reps  # same weight, more reps


def test_bodyweight_work_has_a_rep_pr_and_no_e1rm():
    sets = [lift(1, at(2), "pull_up", 0, 10), lift(2, at(9), "pull_up", 0, 12)]

    pr = lift_pr(sets)

    assert pr.heaviest.reps == 12
    assert pr.best_e1rm is None
    assert pr.e1rm_lb is None


def test_no_sets_means_no_pr():
    assert lift_pr([]) is None


def test_lift_improvement_compares_best_e1rm_across_the_two_windows():
    sets = [
        lift(1, ago(42), "bench_press", 150, 5),
        lift(2, ago(7), "bench_press", 165, 5),
    ]

    result = lift_improvement(sets, NOW)

    assert result.previous == pytest.approx(estimated_1rm(150, 5))
    assert result.current == pytest.approx(estimated_1rm(165, 5))
    assert result.percent == pytest.approx(10)


def test_lift_improvement_needs_weighted_sets_in_both_windows():
    assert lift_improvement([lift(1, ago(7), "squat", 200, 5)], NOW) is None
    assert lift_improvement([lift(1, ago(42), "squat", 200, 5)], NOW) is None
    bodyweight_only = [lift(1, ago(42), "dip", 0, 10), lift(2, ago(7), "dip", 0, 12)]
    assert lift_improvement(bodyweight_only, NOW) is None


def test_volume_change_compares_average_weekly_volume_across_every_lift():
    sets = [
        lift(1, ago(42), "bench_press", 100, 10),  # 1000, previous window
        lift(2, ago(40), "squat", 200, 5),  # 1000, previous window
        lift(3, ago(7), "bench_press", 100, 10),  # 1000, current window
        lift(4, ago(5), "squat", 200, 5),  # 1000
        lift(5, ago(3), "squat", 200, 5),  # 1000, a third workout in the window
    ]

    result = volume_change(sets, NOW, weeks=4)

    assert result.previous == pytest.approx(2000 / 4)  # a weekly average
    assert result.current == pytest.approx(3000 / 4)
    assert result.percent == pytest.approx(50)


def test_volume_change_is_none_without_an_earlier_window_to_compare():
    assert volume_change([lift(1, ago(7), "squat", 200, 5)], NOW) is None
    assert volume_change([], NOW) is None


def test_volume_change_window_includes_its_end_and_excludes_its_start():
    sets = [
        lift(1, ago(28), "squat", 100, 10),  # exactly 4 weeks old: the earlier window
        lift(2, ago(0), "squat", 100, 10),  # right now: the current window
    ]

    result = volume_change(sets, NOW, weeks=4)

    assert result.previous == result.current  # one 1000 lb session in each


def test_bodyweight_sets_add_no_volume():
    sets = [lift(1, ago(42), "dip", 0, 10), lift(2, ago(7), "dip", 0, 12)]
    assert volume_change(sets, NOW) is None  # 0 lb before: nothing to compare with


def test_recent_sessions_counts_only_the_window():
    sessions = lift_sessions(
        [
            lift(1, ago(60), "squat", 200, 5),
            lift(2, ago(20), "squat", 200, 5),
            lift(3, ago(2), "squat", 200, 5),
        ]
    )["squat"]

    assert recent_sessions(sessions, NOW, weeks=4) == 2
    assert recent_sessions(sessions, NOW, weeks=1) == 1
    assert recent_sessions(sessions, NOW, weeks=12) == 3


def test_workouts_in_window_counts_a_workout_once_however_many_sets_or_lifts():
    sets = [
        lift(1, ago(3), "squat", 200, 5, index=1),
        lift(1, ago(3), "squat", 200, 5, index=2),
        lift(1, ago(3), "bench_press", 150, 5),  # same workout, another exercise
        lift(2, ago(10), "squat", 200, 5),
        lift(3, ago(50), "squat", 200, 5),  # outside
    ]

    assert workouts_in_window(sets, NOW, weeks=4) == 2


def test_weekly_lift_volume_counts_sessions_and_fills_empty_weeks():
    sets = [
        lift(1, at(22), "squat", 200, 5, 1),
        lift(1, at(22), "squat", 200, 5, 2),
        lift(2, at(23) + timedelta(days=14), "squat", 210, 5),
    ]

    weeks = weekly_lift_volume(sets, UTC)

    assert [(w.week_start, w.sessions, w.volume_lb) for w in weeks] == [
        (MON, 1, 2000),
        (MON + timedelta(weeks=1), 0, 0),
        (MON + timedelta(weeks=2), 1, 1050),
    ]
    assert weekly_lift_volume([], UTC) == []


def test_weekly_lift_volume_respects_the_zone():
    sunday_night = [lift(1, at(28, 3, 0), "squat", 200, 5)]  # Sunday 19:00 in Vancouver

    assert weekly_lift_volume(sunday_night, VAN)[0].week_start == MON
    assert weekly_lift_volume(sunday_night, UTC)[0].week_start == date(2026, 12, 28)


def test_active_dates_are_the_local_days_with_a_run_or_a_lift():
    runs = [run(at(28, 3, 0), 5, 25)]  # Sunday 27th in Vancouver
    sets = [lift(1, at(22), "squat", 200, 5)]

    assert active_dates(runs, sets, VAN) == {date(2026, 12, 27), date(2026, 12, 22)}
    assert active_dates([], [], VAN) == set()


# --- loading from Postgres ---


@pytest.fixture
def other_user_id(conn):
    return conn.execute(
        "INSERT INTO users (telegram_id) VALUES (%s) RETURNING id", (555111,)
    ).fetchone()["id"]


def add_run(conn, user_id, external_id, when, distance_m, duration_s, hr=None):
    insert_run(
        conn,
        user_id=user_id,
        occurred_at=when,
        source="telegram",
        external_id=external_id,
        distance_m=distance_m,
        duration_s=duration_s,
        avg_heart_rate=hr,
    )


def add_lift(conn, user_id, external_id, when, rows):
    """rows: (exercise name, set_index, weight_lb, reps)."""
    activity_id = conn.execute(
        """
        INSERT INTO activities (user_id, type, occurred_at, source, external_id)
        VALUES (%s, 'lift', %s, 'telegram', %s) RETURNING id
        """,
        (user_id, when, external_id),
    ).fetchone()["id"]
    for name, index, weight, reps in rows:
        conn.execute(
            """
            INSERT INTO lift_sets (activity_id, exercise_id, set_index, weight_lb, reps)
            VALUES (%s, (SELECT id FROM exercises WHERE name = %s), %s, %s, %s)
            """,
            (activity_id, name, index, weight, reps),
        )
    return activity_id


def test_fetch_runs_returns_this_users_runs_oldest_first_as_plain_numbers(
    conn, user_id, other_user_id
):
    add_run(conn, user_id, "r2", at(9), 10000, 3000, hr=150)
    add_run(conn, user_id, "r1", at(2), 5000, 1500)
    add_run(conn, other_user_id, "r3", at(5), 1000, 300)

    runs = fetch_runs(conn, user_id)

    assert [(r.distance_m, r.duration_s, r.avg_heart_rate) for r in runs] == [
        (5000.0, 1500, None),
        (10000.0, 3000, 150),
    ]
    assert all(isinstance(r.distance_m, float) for r in runs)
    assert runs[0].occurred_at < runs[1].occurred_at


def test_fetch_lift_sets_joins_exercise_names_and_scopes_to_the_user(
    conn, user_id, other_user_id
):
    first = add_lift(
        conn,
        user_id,
        "l1",
        at(2),
        [("bench_press", 1, 135, 5), ("bench_press", 2, 155, 3)],
    )
    add_lift(conn, user_id, "l2", at(9), [("squat", 1, 225, 5)])
    add_lift(conn, other_user_id, "l3", at(5), [("deadlift", 1, 315, 3)])

    sets = fetch_lift_sets(conn, user_id)

    assert [(s.exercise, s.set_index, s.weight_lb, s.reps) for s in sets] == [
        ("bench_press", 1, 135.0, 5),
        ("bench_press", 2, 155.0, 3),
        ("squat", 1, 225.0, 5),
    ]
    assert sets[0].activity_id == first
    assert all(isinstance(s.weight_lb, float) for s in sets)


def test_a_user_with_nothing_logged_gets_empty_lists(conn, user_id):
    assert fetch_runs(conn, user_id) == []
    assert fetch_lift_sets(conn, user_id) == []


def test_fetched_records_feed_straight_into_the_stats(conn, user_id):
    add_run(conn, user_id, "r1", ago(42), 5000, 1800)
    add_run(conn, user_id, "r2", ago(7), 5000, 1620)
    add_lift(conn, user_id, "l1", at(22), [("bench_press", 1, 155, 5)])

    runs, sets = fetch_runs(conn, user_id), fetch_lift_sets(conn, user_id)

    assert pace_improvement(runs, NOW).percent == pytest.approx(10)
    assert distance_prs(runs)[0].label == "5k"
    assert lift_pr(sets).heaviest.weight_lb == 155


# --- windowed headline numbers ---


def test_window_pace_is_distance_weighted_over_the_last_four_weeks():
    runs = [
        run(ago(40), 5, 20),  # before the window: ignored
        run(ago(7), 1, 4),
        run(ago(6), 9, 54),  # 58 min over 10 km
    ]

    assert window_pace(runs, NOW) == pytest.approx(58 * 60 / 10)
    assert window_pace([run(ago(40), 5, 20)], NOW) is None
    assert window_pace([], NOW) is None


def test_window_heart_rate_averages_only_runs_that_have_one():
    runs = [
        run(ago(40), 5, 25, hr=190),  # outside the window
        run(ago(10), 5, 25, hr=150),
        run(ago(5), 5, 25),  # no heart rate
        run(ago(2), 5, 25, hr=160),
    ]

    assert window_heart_rate(runs, NOW) == pytest.approx(155)
    assert window_heart_rate([run(ago(2), 5, 25)], NOW) is None
    assert window_heart_rate([], NOW) is None
