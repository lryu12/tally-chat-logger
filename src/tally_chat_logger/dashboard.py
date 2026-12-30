"""The dashboard's web side: the login pages, the session dependency, and the API.

Login is two steps on purpose. Opening the link (GET) only shows a button; the button
(POST) is what spends the one-time token. Telegram and mail scanners fetch links to
build previews, and a login that changed state on GET would be used up before the
person ever tapped it.
"""

import html
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel

from tally_chat_logger.auth import (
    SESSION_COOKIE,
    SESSION_TTL,
    consume_login_token,
    read_session,
    session_secret,
    sign_session,
)
from tally_chat_logger.deps import allowed_user_ids, get_conn, get_now
from tally_chat_logger.frontend import index_response
from tally_chat_logger.stats import HOME_TIMEZONE

logger = logging.getLogger(__name__)

router = APIRouter()

# A strict policy for the little HTML pages: no scripts, forms only to ourselves.
_PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'",
}

_STYLE = """
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0f1420;
color:#eaeef6;font-family:system-ui,-apple-system,sans-serif;font-weight:300}
main{max-width:360px;padding:32px;text-align:center}
h1{font-weight:200;font-size:34px;letter-spacing:-0.03em;margin:0 0 12px}
p{color:#8a94a8;line-height:1.6;margin:0 0 24px}
button{font:inherit;font-weight:500;background:#eaeef6;color:#121826;border:0;
border-radius:99px;padding:14px 34px;cursor:pointer}
"""


def _page(heading: str, body_html: str, status: int = 200) -> HTMLResponse:
    document = (
        "<!doctype html><html lang=en><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>Tally</title><style>{_STYLE}</style>"
        f"<main><h1>{html.escape(heading)}</h1>{body_html}</main></html>"
    )
    return HTMLResponse(document, status_code=status, headers=_PAGE_HEADERS)


def _cookie_secure() -> bool:
    """Mark the cookie Secure whenever the dashboard is served over https."""
    return os.environ.get("PUBLIC_BASE_URL", "").startswith("https://")


# --- login ---


@router.get("/auth/login")
def login_page(token: str = "") -> HTMLResponse:
    """Show the button. Changes nothing, so a link preview or a scanner opening this
    URL cannot use the token up."""
    if session_secret() is None:
        return _page("Not set up", "<p>The dashboard login is not configured.</p>", 503)
    # URL-encode for the URL, then HTML-escape for the attribute: two layers, two escapes.
    action = html.escape(f"/auth/login?token={quote(token, safe='')}", quote=True)
    return _page(
        "Open your dashboard",
        f"<p>Tap to sign in. This link works once.</p>"
        f'<form method=post action="{action}"><button>Continue</button></form>',
    )


@router.post("/auth/login")
def login(
    conn: Annotated[psycopg.Connection, Depends(get_conn)],
    now: Annotated[datetime, Depends(get_now)],
    token: str = "",
) -> Response:
    secret = session_secret()
    if secret is None:
        return _page("Not set up", "<p>The dashboard login is not configured.</p>", 503)
    user_id = consume_login_token(conn, token, now)
    if user_id is None:
        # Unknown, used, and expired look the same: no hint about which.
        return _page(
            "Link expired",
            "<p>This link has expired or was already used. Send /dashboard to the "
            "bot for a new one.</p>",
            400,
        )
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        sign_session(user_id, secret),
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        path="/",
    )
    for name, value in _PAGE_HEADERS.items():
        response.headers[name] = value
    return response


@router.post("/auth/logout")
def logout() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response


# --- who is asking ---


@dataclass(frozen=True)
class CurrentUser:
    id: int
    timezone: ZoneInfo


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        logger.error("unknown timezone %r, using the home zone", name)
        return HOME_TIMEZONE


def _resolve_user(request: Request, conn: psycopg.Connection) -> CurrentUser | None:
    """The user a valid session cookie names, or None. The allowlist is checked on
    every request, not only at login, so removing an id from it ends dashboard access
    at once instead of when the cookie runs out."""
    secret = session_secret()
    if secret is None:
        return None
    user_id = read_session(request.cookies.get(SESSION_COOKIE), secret)
    if user_id is None:
        return None
    row = conn.execute(
        "SELECT id, telegram_id, timezone FROM users WHERE id = %s", (user_id,)
    ).fetchone()
    if row is None or row["telegram_id"] not in allowed_user_ids():
        return None
    return CurrentUser(id=row["id"], timezone=_zone(row["timezone"]))


def current_user(
    request: Request, conn: Annotated[psycopg.Connection, Depends(get_conn)]
) -> CurrentUser:
    user = _resolve_user(request, conn)
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user


# --- pages and API ---


@router.get("/")
def home() -> Response:
    """The built dashboard when there is one. It is static, so this touches no database:
    the app asks the API who is logged in and shows the login prompt itself. Without a
    build (a plain checkout, tests) it is a one-line placeholder."""
    built = index_response()
    if built is not None:
        return built
    return _page("Tally", "<p>Send /dashboard to the bot for a login link.</p>")


class MeOut(BaseModel):
    id: int
    timezone: str


@router.get("/api/me", response_model=MeOut)
def me(user: Annotated[CurrentUser, Depends(current_user)]) -> MeOut:
    return MeOut(id=user.id, timezone=user.timezone.key)
