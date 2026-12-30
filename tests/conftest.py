import pytest

from tally_chat_logger.db import connect


@pytest.fixture
def conn():
    conn = connect()
    yield conn
    conn.rollback()
    conn.close()


@pytest.fixture
def user_id(conn):
    cur = conn.execute(
        """
        INSERT INTO users (telegram_id)
        VALUES (%s)
        RETURNING id
        """,
        (787878,),
    )

    row = cur.fetchone()
    return row["id"]


@pytest.fixture(autouse=True)
def no_front_end_build(monkeypatch, tmp_path):
    """Start every test as if the front end had not been built, so results never
    depend on whether `npm run build` was run on this machine. The front-end tests
    point WEB_DIST at a fake build of their own."""
    monkeypatch.setenv("WEB_DIST", str(tmp_path / "no-build"))
