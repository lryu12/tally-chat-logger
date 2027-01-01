from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tally_chat_logger.activities import insert_run
from tally_chat_logger.app import app
from tally_chat_logger.auth import SESSION_COOKIE, sign_session
from tally_chat_logger.deps import get_conn, get_now

BASE = "https://tally.example.test"
SECRET = "s" * 40
ME = 424242
# Saturday 26 Dec 2026, 12:00 UTC (04:00 in Vancouver). The week starts Mon 21 Dec.
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", f"{ME},555333")
    monkeypatch.setenv("SESSION_SECRET", SECRET)


@pytest.fixture
def clock():
    return {"now": NOW}


@pytest.fixture
def client(conn, clock):
    conn.execute("SELECT 1")

    def test_conn():
        yield conn

    app.dependency_overrides[get_conn] = test_conn
    app.dependency_overrides[get_now] = lambda: clock["now"]
    yield TestClient(app, base_url=BASE)
    app.dependency_overrides.clear()


def make_user(conn, telegram_id=ME, timezone=None):
    user_id = conn.execute(
        """
        INSERT INTO users (telegram_id) VALUES (%s)
        ON CONFLICT (telegram_id) DO UPDATE SET telegram_id = EXCLUDED.telegram_id
        RETURNING id
        """,
        (telegram_id,),
    ).fetchone()["id"]
    if timezone:
        conn.execute(
            "UPDATE users SET timezone = %s WHERE id = %s", (timezone, user_id)
        )
    return user_id


@pytest.fixture
def me(client, conn):
    """A logged-in user: the browser holds a valid session cookie."""
    user_id = make_user(conn)
    client.cookies.set(
        SESSION_COOKIE, sign_session(user_id, SECRET), domain="tally.example.test"
    )
    return user_id


def add_run(conn, user_id, key, when, km, minutes, hr=None):
    insert_run(
        conn,
        user_id=user_id,
        occurred_at=when,
        source="telegram",
        external_id=key,
        distance_m=km * 1000,
        duration_s=round(minutes * 60),
        avg_heart_rate=hr,
    )


def add_lift(conn, user_id, key, when, rows):
    """rows: (exercise name, set_index, weight_lb, reps)."""
    activity_id = conn.execute(
        """
        INSERT INTO activities (user_id, type, occurred_at, source, external_id)
        VALUES (%s, 'lift', %s, 'telegram', %s) RETURNING id
        """,
        (user_id, when, key),
    ).fetchone()["id"]
    for name, index, weight, reps in rows:
        conn.execute(
            """
            INSERT INTO lift_sets (activity_id, exercise_id, set_index, weight_lb, reps)
            VALUES (%s, (SELECT id FROM exercises WHERE name = %s), %s, %s, %s)
            """,
            (activity_id, name, index, weight, reps),
        )


def at(day, hour=12, month=12):
    return datetime(2026, month, day, hour, tzinfo=UTC)


@pytest.fixture
def training(conn, me):
    """A fortnight of training, with one older run in the previous 4-week window."""
    add_run(conn, me, "r0", at(20, month=11), 5, 27)  # 5:24/km, 36 days ago
    add_run(conn, me, "r1", at(22), 5, 25, hr=150)  # Tue, 5:00/km
    add_run(conn, me, "r2", at(24, 18), 10, 55, hr=160)  # Thu
    add_lift(
        conn, me, "l1", at(23), [("bench_press", 1, 155, 5), ("bench_press", 2, 155, 5)]
    )
    add_lift(conn, me, "l2", at(25), [("squat", 1, 225, 5)])
    return me


# --- every endpoint needs the login ---


@pytest.mark.parametrize(
    "path",
    [
        "/api/me",
        "/api/overview",
        "/api/runs",
        "/api/lifts",
        "/api/lift-stats",
        "/api/lifts/squat",
    ],
)
def test_every_endpoint_refuses_a_visitor_who_is_not_logged_in(client, path):
    assert client.get(path).status_code == 401


def test_the_api_has_no_public_documentation(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


# --- overview ---


def test_overview_describes_this_week(client, training):
    body = client.get("/api/overview").json()

    assert (body["today"], body["week_start"]) == ("2026-12-26", "2026-12-21")
    assert body["weekly_runs"] == 2
    assert body["weekly_distance_m"] == 15000
    assert body["weekly_lift_workouts"] == 2
    assert body["weekly_lift_volume_lb"] == 155 * 5 * 2 + 225 * 5


def test_the_week_strip_marks_the_days_with_a_run_or_a_lift(client, training):
    days = client.get("/api/overview").json()["days"]

    assert [d["weekday"] for d in days] == [
        "Mon",
        "Tue",
        "Wed",
        "Thu",
        "Fri",
        "Sat",
        "Sun",
    ]
    assert [(d["date"][-2:], d["run"], d["lift"]) for d in days] == [
        ("21", False, False),
        ("22", True, False),
        ("23", False, True),
        ("24", True, False),
        ("25", False, True),
        ("26", False, False),
        ("27", False, False),
    ]


def test_goals_show_progress_against_the_weekly_targets(client, training):
    goals = client.get("/api/overview").json()["goals"]

    assert goals["runs"] == {"done": 2, "goal": 4}
    assert goals["lifts"] == {"done": 2, "goal": 3}
    assert goals["distance_km"] == {"done": 15, "goal": 40}


def test_overview_headline_numbers_use_the_last_four_weeks(client, training):
    body = client.get("/api/overview").json()

    # Last 28 days hold the 5 km and 10 km runs: 80 minutes over 15 km.
    assert body["avg_pace_s_per_km"] == pytest.approx(4800 / 15)
    assert body["avg_heart_rate"] == pytest.approx(155)
    # The 27:00 5k on 20 Nov is the previous window: 324 s/km before, 320 now.
    improvement = body["pace_improvement"]
    assert improvement["previous"] == pytest.approx(324)
    assert improvement["current"] == pytest.approx(320)
    assert improvement["percent"] == pytest.approx(4 / 324 * 100)


def test_the_5k_pr_is_the_fastest_pace_near_5k(client, training):
    pr = client.get("/api/overview").json()["pr_5k"]

    assert pr["distance"] == "5k"
    assert pr["run_date"] == "2026-12-22"
    assert pr["duration_s"] == 1500
    assert pr["equivalent_time_s"] == pytest.approx(1500)


def test_a_week_belongs_to_the_users_own_time_zone(client, conn, clock):
    # Sunday 27 Dec 19:00 in Vancouver is Monday 28 Dec 03:00 UTC, which is Monday
    # 12:00 in Seoul. "Now" is Monday 28 Dec 12:00 UTC.
    clock["now"] = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    run_moment = datetime(2026, 12, 28, 3, 0, tzinfo=UTC)

    vancouver = make_user(conn, timezone="America/Vancouver")
    add_run(conn, vancouver, "v", run_moment, 5, 25)
    client.cookies.set(
        SESSION_COOKIE, sign_session(vancouver, SECRET), domain="tally.example.test"
    )
    in_vancouver = client.get("/api/overview").json()

    conn.execute("UPDATE users SET timezone = 'Asia/Seoul' WHERE id = %s", (vancouver,))
    in_seoul = client.get("/api/overview").json()

    assert in_vancouver["week_start"] == "2026-12-28"
    assert in_vancouver["weekly_runs"] == 0  # the run was last Sunday, in Vancouver
    assert in_seoul["weekly_runs"] == 1  # the same run is this Monday in Seoul


def test_an_empty_account_gets_zeros_and_nulls_not_errors(client, me):
    body = client.get("/api/overview").json()

    assert body["weekly_runs"] == 0 and body["weekly_distance_m"] == 0
    assert body["avg_pace_s_per_km"] is None
    assert body["avg_heart_rate"] is None
    assert body["pace_improvement"] is None
    assert body["pr_5k"] is None
    assert all(not d["run"] and not d["lift"] for d in body["days"])


# --- runs ---


def test_runs_returns_dense_weeks_prs_and_improvement(client, training):
    body = client.get("/api/runs?weeks=6").json()

    weeks = body["weeks"]
    assert len(weeks) == 6
    assert weeks[-1]["week_start"] == "2026-12-21"
    assert (weeks[-1]["runs"], weeks[-1]["distance_m"], weeks[-1]["longest_m"]) == (
        2,
        15000,
        10000,
    )
    assert weeks[-1]["pace_s_per_km"] == pytest.approx(320)
    assert weeks[-1]["avg_heart_rate"] == pytest.approx(155)
    # Weeks between the November run and this fortnight are zeros, not gaps.
    quiet = [w for w in weeks if w["runs"] == 0]
    assert quiet and all(
        w["pace_s_per_km"] is None and w["distance_m"] == 0 for w in quiet
    )
    assert [p["distance"] for p in body["prs"]] == ["5k", "10k"]
    assert body["pace_improvement"]["percent"] > 0
    assert body["distance_change"]["current"] == 15000


def test_the_weeks_parameter_limits_the_series(client, training):
    assert len(client.get("/api/runs?weeks=1").json()["weeks"]) == 1
    default = client.get("/api/runs").json()["weeks"]
    assert len(default) <= 12 and default[-1]["week_start"] == "2026-12-21"


@pytest.mark.parametrize("weeks", ["0", "-1", "105", "abc", ""])
def test_the_weeks_parameter_is_validated(client, me, weeks):
    assert client.get(f"/api/runs?weeks={weeks}").status_code == 422
    assert client.get(f"/api/lifts/squat?weeks={weeks}").status_code == 422


def test_an_account_with_no_runs_gets_an_empty_series(client, me):
    body = client.get("/api/runs").json()

    assert body == {
        "weeks": [],
        "prs": [],
        "pace_improvement": None,
        "distance_change": None,
    }


def test_runs_never_include_another_users_data(client, conn, training):
    other = make_user(conn, telegram_id=555333)
    add_run(conn, other, "o1", at(23), 21.1, 100, hr=170)

    body = client.get("/api/runs").json()

    assert body["weeks"][-1]["distance_m"] == 15000
    assert "half marathon" not in [p["distance"] for p in body["prs"]]


# --- lifts ---


def test_lifts_with_equal_frequency_list_the_most_recent_first(client, training):
    body = client.get("/api/lifts").json()

    # One session each lately and in all, so the tie goes to the more recent: squat, Dec 25.
    assert [x["exercise"] for x in body] == ["squat", "bench_press"]
    bench = body[1]
    assert bench["sessions"] == 1
    assert bench["last_session"] == "2026-12-23"
    assert bench["best_e1rm_lb"] == pytest.approx(155 * (1 + 5 / 30))
    assert bench["improvement_percent"] is None  # nothing in the earlier window


def test_one_exercise_in_detail(client, conn, training):
    # An earlier session in the previous 4-week window, so there is something to compare.
    add_lift(conn, training, "l0", at(10, month=11), [("bench_press", 1, 145, 5)])

    body = client.get("/api/lifts/bench_press").json()

    assert body["exercise"] == "bench_press"
    assert [s["date"] for s in body["sessions"]] == ["2026-11-10", "2026-12-23"]
    last = body["sessions"][-1]
    assert (last["sets"], last["total_reps"], last["top_weight_lb"]) == (2, 10, 155)
    assert last["volume_lb"] == 155 * 10
    assert body["pr"]["heaviest"] == {"date": "2026-12-23", "weight_lb": 155, "reps": 5}
    assert body["pr"]["best_e1rm_lb"] == pytest.approx(155 * (1 + 5 / 30))
    assert body["weekly"][-1] == {
        "week_start": "2026-12-21",
        "sessions": 1,
        "volume_lb": 1550,
    }
    assert body["improvement"]["percent"] == pytest.approx(
        (155 * (1 + 5 / 30) - 145 * (1 + 5 / 30)) / (145 * (1 + 5 / 30)) * 100
    )


def test_sessions_are_limited_to_the_requested_weeks(client, conn, training):
    add_lift(conn, training, "old", at(1, month=9), [("bench_press", 1, 100, 5)])

    sessions = client.get("/api/lifts/bench_press?weeks=4").json()["sessions"]

    assert [s["date"] for s in sessions] == ["2026-12-23"]


def test_an_exercise_you_never_logged_is_not_found(client, training):
    assert client.get("/api/lifts/deadlift").status_code == 404
    assert client.get("/api/lifts/not_an_exercise").status_code == 404


def test_another_users_exercise_looks_like_one_that_does_not_exist(client, conn, me):
    other = make_user(conn, telegram_id=555333)
    add_lift(conn, other, "o", at(23), [("deadlift", 1, 405, 1)])

    assert client.get("/api/lifts/deadlift").status_code == 404
    assert client.get("/api/lifts").json() == []


def test_bodyweight_work_has_no_estimated_1rm_and_a_rep_pr(client, conn, me):
    add_lift(conn, me, "bw", at(23), [("pull_up", 1, 0, 10), ("pull_up", 2, 0, 12)])

    body = client.get("/api/lifts/pull_up").json()

    assert body["pr"]["best_e1rm_lb"] is None
    assert body["pr"]["best_e1rm_set"] is None
    assert body["pr"]["heaviest"]["reps"] == 12
    assert body["improvement"] is None


def test_lift_dates_follow_the_users_time_zone(client, conn, me):
    # 03:00 UTC on the 24th is the evening of the 23rd in Vancouver.
    add_lift(
        conn,
        me,
        "late",
        datetime(2026, 12, 24, 3, 0, tzinfo=UTC),
        [("squat", 1, 200, 5)],
    )

    vancouver = client.get("/api/lifts").json()[0]["last_session"]
    conn.execute("UPDATE users SET timezone = 'Asia/Seoul' WHERE id = %s", (me,))
    seoul = client.get("/api/lifts").json()[0]["last_session"]

    assert (vancouver, seoul) == ("2026-12-23", "2026-12-24")


def test_responses_are_json_safe_for_awkward_data(client, conn, me):
    # A tiny run and a zero-weight lift must not produce NaN or infinity, which JSON
    # cannot carry and would turn into a server error.
    add_run(conn, me, "tiny", at(22), 0.01, 0.5)
    add_lift(conn, me, "zero", at(23), [("dip", 1, 0, 8)])

    for path in ("/api/overview", "/api/runs", "/api/lifts", "/api/lifts/dip"):
        assert client.get(path).status_code == 200, path


def test_a_run_is_visible_the_moment_it_is_a_second_old(client, conn, me, clock):
    clock["now"] = at(26)
    add_run(conn, me, "fresh", clock["now"] - timedelta(seconds=1), 5, 25)

    assert client.get("/api/overview").json()["weekly_runs"] == 1


# --- settings: goals and time zone ---


def test_me_reports_the_default_goals(client, me):
    assert client.get("/api/me").json()["goals"] == {
        "runs": 4,
        "lifts": 3,
        "distance_km": 40,
    }


def test_saved_goals_come_back_and_drive_the_weekly_ring(client, me, training):
    saved = client.put("/api/me/goals", json={"runs": 6, "lifts": 2, "distance_km": 25})

    assert saved.status_code == 200
    assert saved.json()["goals"] == {"runs": 6, "lifts": 2, "distance_km": 25}
    assert client.get("/api/me").json()["goals"] == saved.json()["goals"]
    goals = client.get("/api/overview").json()["goals"]
    assert goals["runs"] == {"done": 2, "goal": 6}
    assert goals["lifts"] == {"done": 2, "goal": 2}
    assert goals["distance_km"] == {"done": 15, "goal": 25}


@pytest.mark.parametrize(
    "body",
    [
        {"runs": 0, "lifts": 3, "distance_km": 40},  # below the minimum
        {"runs": 15, "lifts": 3, "distance_km": 40},  # above the maximum
        {"runs": 4, "lifts": 3, "distance_km": 501},
        {"runs": 4, "lifts": 3, "distance_km": 40.5},  # whole kilometres only
        {"runs": "four", "lifts": 3, "distance_km": 40},
        {"runs": 4, "lifts": 3},  # missing a field
        {"runs": 4, "lifts": 3, "distance_km": 40, "id": 1},  # nothing extra
    ],
)
def test_bad_goals_are_refused_and_change_nothing(client, me, body):
    response = client.put("/api/me/goals", json=body)

    assert response.status_code == 422
    assert client.get("/api/me").json()["goals"] == {
        "runs": 4,
        "lifts": 3,
        "distance_km": 40,
    }


def test_goals_belong_to_the_user_who_set_them(client, conn, me):
    other = make_user(conn, 555333)

    client.put("/api/me/goals", json={"runs": 9, "lifts": 9, "distance_km": 99})

    row = conn.execute("SELECT goal_runs FROM users WHERE id = %s", (other,)).fetchone()
    assert row["goal_runs"] == 4


def test_the_week_follows_the_saved_time_zone(client, conn, me, clock):
    # Sun 27 Dec 20:00 UTC is Sunday 12:00 in Vancouver but Monday 05:00 in Seoul,
    # which is already the next week.
    clock["now"] = datetime(2026, 12, 27, 20, 0, tzinfo=UTC)
    assert client.get("/api/overview").json()["week_start"] == "2026-12-21"

    client.put("/api/me/timezone", json={"timezone": "Asia/Seoul"})

    assert client.get("/api/overview").json()["week_start"] == "2026-12-28"


@pytest.mark.parametrize(
    "name",
    ["Mars/Base", "", "../../etc/passwd", "america/vancouver ", "x" * 65, "UTC; DROP"],
)
def test_an_unknown_time_zone_is_refused(client, me, name):
    response = client.put("/api/me/timezone", json={"timezone": name})

    assert response.status_code == 422
    assert client.get("/api/me").json()["timezone"] == "America/Vancouver"


def test_settings_need_a_login(client):
    goals = {"runs": 4, "lifts": 3, "distance_km": 40}

    assert client.put("/api/me/goals", json=goals).status_code == 401
    assert client.put("/api/me/timezone", json={"timezone": "UTC"}).status_code == 401


def test_settings_are_not_accepted_from_a_plain_form_post(client, me):
    """A form on another site can only send form encoding; the API wants JSON."""
    response = client.put(
        "/api/me/goals", data={"runs": 1, "lifts": 1, "distance_km": 1}
    )

    assert response.status_code == 422


# --- lifts: most often trained first, and the overall numbers ---


@pytest.fixture
def stronger(conn, training):
    """Two lifts that each got stronger, bench in more sessions than squat.

    NOW is Sat 26 Dec. With a 4-week window the current one is 28 Nov to 26 Dec.
    bench: 145x5 on 10 Nov, then 155x5 (x2 sets) on 23 Dec and 155x5 on 16 Dec.
    squat: 200x5 on 12 Nov, then 225x5 on 25 Dec (from `training`).
    """
    add_lift(conn, training, "b0", at(10, month=11), [("bench_press", 1, 145, 5)])
    add_lift(conn, training, "b1", at(16), [("bench_press", 1, 155, 5)])
    add_lift(conn, training, "s0", at(12, month=11), [("squat", 1, 200, 5)])
    return training


def test_lifts_are_listed_by_how_often_they_were_trained_not_how_recently(
    client, stronger
):
    body = client.get("/api/lifts?weeks=4").json()

    # Bench: 2 sessions this window (16 and 23 Dec); squat: 1 (25 Dec), though squat
    # was trained more recently.
    assert [(x["exercise"], x["recent_sessions"]) for x in body] == [
        ("bench_press", 2),
        ("squat", 1),
    ]


def test_the_window_decides_what_counts_as_often(client, stronger):
    # Over 12 weeks bench has 3 sessions and squat 2: same order, bigger numbers.
    body = client.get("/api/lifts?weeks=12").json()
    assert [(x["exercise"], x["recent_sessions"]) for x in body] == [
        ("bench_press", 3),
        ("squat", 2),
    ]
    # Over one week only the 25 Dec squat and the 23 Dec bench fall inside; the older
    # bench session on 16 Dec does not.
    one = {
        x["exercise"]: x["recent_sessions"]
        for x in client.get("/api/lifts?weeks=1").json()
    }
    assert one == {"bench_press": 1, "squat": 1}


def test_a_lift_not_trained_in_the_window_is_listed_last_not_dropped(
    client, conn, stronger
):
    add_lift(conn, stronger, "old", at(1, month=9), [("deadlift", 1, 300, 3)])

    body = client.get("/api/lifts?weeks=4").json()

    assert [x["exercise"] for x in body][-1] == "deadlift"
    assert body[-1]["recent_sessions"] == 0


def test_each_lifts_improvement_follows_the_window(client, stronger):
    body = {x["exercise"]: x for x in client.get("/api/lifts?weeks=4").json()}

    # Same reps, so the 1RM moves with the weight: 145 to 155 is +6.9%.
    assert body["bench_press"]["improvement_percent"] == pytest.approx(10 / 145 * 100)
    assert body["squat"]["improvement_percent"] == pytest.approx(12.5)


def test_lift_stats_name_the_biggest_improvement(client, stronger):
    body = client.get("/api/lift-stats?weeks=4").json()

    best = body["biggest_improvement"]
    assert best["exercise"] == "squat"  # +12.5% beats bench's +6.9%
    assert best["percent"] == pytest.approx(12.5)
    assert best["previous_lb"] == pytest.approx(200 * (1 + 5 / 30))
    assert best["current_lb"] == pytest.approx(225 * (1 + 5 / 30))
    assert [g["exercise"] for g in body["improvements"]] == ["squat", "bench_press"]
    assert body["average_improvement_percent"] == pytest.approx((12.5 + 100 / 14.5) / 2)


def test_lift_stats_volume_is_a_weekly_average_over_every_lift(client, stronger):
    body = client.get("/api/lift-stats?weeks=4").json()

    # Earlier 4 weeks: bench 145x5 + squat 200x5 = 725 + 1000. This 4 weeks: bench 155x5
    # on 16 Dec and 155x5x2 on 23 Dec = 775 + 1550, squat 225x5 = 1125.
    volume = body["volume"]
    assert volume["previous"] == pytest.approx((725 + 1000) / 4)
    assert volume["current"] == pytest.approx((775 + 1550 + 1125) / 4)
    assert volume["percent"] == pytest.approx((3450 - 1725) / 1725 * 100)
    assert body["workouts"] == 3  # 16, 23 and 25 Dec


def test_lift_stats_chart_adds_every_exercise_together(client, stronger):
    body = client.get("/api/lift-stats?weeks=4").json()

    weeks = body["weekly_volume"]
    assert weeks[0]["week_start"] == "2026-11-09"  # the first week with a lift
    assert len(weeks) == 7  # 9 Nov to 21 Dec: no padding before the first lift
    assert weeks[-1]["week_start"] == "2026-12-21"
    # The week of 21 Dec: bench 155x5x2 (23 Dec) and squat 225x5 (25 Dec).
    assert weeks[-1]["volume_lb"] == pytest.approx(1550 + 1125)
    assert weeks[-1]["sessions"] == 2


def test_the_chart_shows_twelve_weeks_for_a_short_window_and_more_for_a_long_one(
    client, conn, stronger
):
    add_lift(
        conn, stronger, "old", at(1, month=9), [("deadlift", 1, 300, 3)]
    )  # week of 31 Aug

    short = client.get("/api/lift-stats?weeks=4").json()["weekly_volume"]
    long = client.get("/api/lift-stats?weeks=26").json()["weekly_volume"]

    assert len(short) == 12  # capped: 12 weeks ending this week
    assert short[-1]["week_start"] == "2026-12-21"
    assert len(long) == 17  # everything since 31 Aug, fewer than the 26 asked for


def test_lift_stats_have_no_winner_when_nothing_got_stronger(client, conn, me):
    add_lift(conn, me, "a", at(10, month=11), [("squat", 1, 250, 5)])
    add_lift(conn, me, "b", at(20), [("squat", 1, 225, 5)])  # weaker than before

    body = client.get("/api/lift-stats?weeks=4").json()

    assert body["biggest_improvement"] is None  # a drop is not an improvement
    assert body["improvements"][0]["percent"] < 0  # but the ranking still shows it


def test_lift_stats_with_no_lifts_are_empty_not_an_error(client, me):
    body = client.get("/api/lift-stats").json()

    assert body["biggest_improvement"] is None
    assert body["average_improvement_percent"] is None
    assert body["volume"] is None
    assert body["weekly_volume"] == []
    assert body["workouts"] == 0


@pytest.mark.parametrize("weeks", [0, 105, -1, "x"])
def test_lift_stats_refuse_a_silly_window(client, me, weeks):
    assert client.get(f"/api/lift-stats?weeks={weeks}").status_code == 422
    assert client.get(f"/api/lifts?weeks={weeks}").status_code == 422
