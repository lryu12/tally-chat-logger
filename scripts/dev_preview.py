"""Live preview of the dashboard on made-up data, in one command.

    uv run --env-file .env python scripts/dev_preview.py

Creates (or reuses) a separate `tally_demo` database next to your dev one, applies the
migrations, fills it with sample runs and lifts, starts FastAPI and Vite's hot-reloading
dev server, and prints a one-time login link. Your real data is never touched. Ctrl-C
stops both servers; the demo database stays, so the next start is quick.

Options: --api-port (default 8000), --web-port (default 5173), --reseed.
"""

import argparse
import os
import random
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
DEMO_DB = "tally_demo"
DEMO_TELEGRAM_ID = 1


def with_database(url: str, name: str) -> str:
    """The same server and login as `url`, pointed at another database."""
    return urlsplit(url)._replace(path=f"/{name}").geturl()


def ensure_database(base_url: str) -> None:
    admin = with_database(base_url, "postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (DEMO_DB,)
        ).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DEMO_DB)))
            print(f"created database {DEMO_DB}")


def migrate(url: str) -> None:
    env = {**os.environ, "DATABASE_URL": url}
    done = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise SystemExit(f"migrations failed:\n{done.stderr}")


def seed(url: str, force: bool) -> int:
    """Sample data: ~15 weeks of running with slowly improving pace, and two lifts
    that climb. Returns the demo user's id."""
    rng = random.Random(4)
    now = datetime.now(UTC)
    with psycopg.connect(url, autocommit=True) as conn:
        row = conn.execute(
            "SELECT id FROM users WHERE telegram_id = %s", (DEMO_TELEGRAM_ID,)
        ).fetchone()
        if row and not force:
            return row[0]
        conn.execute("DELETE FROM users WHERE telegram_id = %s", (DEMO_TELEGRAM_ID,))
        uid = conn.execute(
            "INSERT INTO users (telegram_id) VALUES (%s) RETURNING id",
            (DEMO_TELEGRAM_ID,),
        ).fetchone()[0]

        def activity(kind: str, when: datetime, external_id: str) -> int:
            return conn.execute(
                """INSERT INTO activities (user_id, type, occurred_at, source, external_id)
                   VALUES (%s, %s, %s, 'import', %s) RETURNING id""",
                (uid, kind, when, external_id),
            ).fetchone()[0]

        n = 0
        for weeks_ago in range(14, -1, -1):
            for weekday, km in [(0, 5), (2, 8), (4, 10 if weeks_ago % 3 else 21.1)]:
                when = (
                    now
                    - timedelta(weeks=weeks_ago)
                    - timedelta(days=now.weekday() - weekday)
                )
                if when > now:
                    continue
                n += 1
                pace = 345 - (14 - weeks_ago) * 2.2 + rng.uniform(-6, 6)
                a = activity("run", when, f"demo-run-{n}")
                conn.execute(
                    "INSERT INTO runs (activity_id, distance_m, duration_s, avg_heart_rate) VALUES (%s, %s, %s, %s)",
                    (a, km * 1000, int(km * pace), rng.randint(148, 162)),
                )
        for name, base in (("bench press", 135), ("squat", 175)):
            exercise = conn.execute(
                """INSERT INTO exercises (name) VALUES (%s)
                   ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id""",
                (name,),
            ).fetchone()[0]
            for weeks_ago in range(14, -1, -1):
                n += 1
                a = activity(
                    "lift", now - timedelta(weeks=weeks_ago, days=1), f"demo-lift-{n}"
                )
                for i in range(1, 4):
                    conn.execute(
                        """INSERT INTO lift_sets (activity_id, exercise_id, set_index, weight_lb, reps)
                           VALUES (%s, %s, %s, %s, 8)""",
                        (a, exercise, i, base + (14 - weeks_ago) * 2.5),
                    )
        return uid


def wait_for(
    url: str, name: str, proc: subprocess.Popen, log: Path, seconds: float = 30
) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            tail = "\n".join(log.read_text().splitlines()[-12:])
            raise SystemExit(f"{name} exited:\n{tail}")
        try:
            urllib.request.urlopen(url, timeout=1)
            return
        except urllib.error.HTTPError:
            return  # it answered, which is all we are checking
        except OSError:
            time.sleep(0.3)
    raise SystemExit(f"{name} did not start within {seconds:.0f}s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=5173)
    parser.add_argument("--reseed", action="store_true", help="rebuild the sample data")
    args = parser.parse_args()

    base = os.environ.get("DATABASE_URL")
    if not base:
        raise SystemExit(
            "DATABASE_URL is not set; run with: uv run --env-file .env python scripts/dev_preview.py"
        )
    url = with_database(base, DEMO_DB)
    if urlsplit(base).path == urlsplit(url).path:
        raise SystemExit("refusing to use your real database as the demo one")

    ensure_database(base)
    migrate(url)
    uid = seed(url, args.reseed)

    web = f"http://localhost:{args.web_port}"
    env = {
        **os.environ,
        "DATABASE_URL": url,
        "SESSION_SECRET": secrets.token_urlsafe(48),
        "TELEGRAM_ALLOWED_USER_IDS": str(DEMO_TELEGRAM_ID),
        "PUBLIC_BASE_URL": web,
        "TALLY_API": f"http://localhost:{args.api_port}",
    }
    logs = Path(tempfile.mkdtemp(prefix="tally-preview-"))
    api_log, web_log = logs / "api.log", logs / "web.log"
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "tally_chat_logger.app:app",
            "--port",
            str(args.api_port),
        ],
        cwd=ROOT,
        env=env,
        stdout=api_log.open("w"),
        stderr=subprocess.STDOUT,
    )
    vite = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", str(args.web_port), "--strictPort"],
        cwd=ROOT / "web",
        env=env,
        stdout=web_log.open("w"),
        stderr=subprocess.STDOUT,
    )
    try:
        wait_for(f"http://localhost:{args.api_port}/docs", "the API", api, api_log)
        wait_for(web, "Vite", vite, web_log)
        from tally_chat_logger.auth import create_login_token

        with psycopg.connect(url, autocommit=True) as conn:
            token = create_login_token(conn, uid, datetime.now(UTC))
        print(
            f"\nSample data, not yours. Open once and tap the button (valid 5 minutes):\n\n  {web}/auth/login?token={token}\n",
            flush=True,
        )
        print(
            f"Then use {web}/ . Edits hot-reload. Ctrl-C to stop. Server logs: {logs}",
            flush=True,
        )
        api.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (api, vite):
            proc.terminate()
        for proc in (api, vite):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
