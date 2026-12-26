"""Serve the built dashboard (web/dist) from the same app as the API.

One service hosts both, so the login cookie is same-origin and there is nothing extra
to deploy. Where the built files are is read at request time from WEB_DIST (default
`web/dist`, relative to the working directory), so tests and a checkout that has not
run `npm run build` simply have no front end and the routes answer 404.
"""

import mimetypes
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

router = APIRouter()

# The slim Python image's MIME table does not know web fonts, and the app bundles one.
mimetypes.add_type("font/woff2", ".woff2")

# Everything the page loads is self-hosted (scripts, styles, fonts), so it can say so.
# Styles allow inline because ECharts sets some on its own elements.
_INDEX_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
}

# Paths that belong to the server. A GET to one that does not exist is a 404, never
# the app's HTML, so a mistyped API call fails visibly instead of returning a web page.
_RESERVED = {"api", "auth", "telegram", "health", "healthz", "assets"}


def dist_dir() -> Path | None:
    path = Path(os.environ.get("WEB_DIST", "web/dist"))
    return path if (path / "index.html").is_file() else None


def index_response() -> Response | None:
    """The app's entry page, or None if the front end has not been built."""
    dist = dist_dir()
    if dist is None:
        return None
    return FileResponse(
        dist / "index.html", media_type="text/html", headers=_INDEX_HEADERS
    )


@router.get("/assets/{path:path}", include_in_schema=False)
def asset(path: str) -> FileResponse:
    dist = dist_dir()
    if dist is None:
        raise HTTPException(status_code=404)
    root = (dist / "assets").resolve()
    file = (root / path).resolve()
    # resolve() collapses any ../ segments, so this refuses anything outside assets/.
    if not file.is_relative_to(root) or not file.is_file():
        raise HTTPException(status_code=404)
    # Build output names carry a content hash, so a changed file has a new URL.
    return FileResponse(
        file, headers={"Cache-Control": "public, max-age=31536000, immutable"}
    )


@router.get("/{path:path}", include_in_schema=False)
def page(path: str) -> Response:
    """Any other page path gets the app, which does its own routing in the browser."""
    if path.split("/", 1)[0] in _RESERVED:
        raise HTTPException(status_code=404)
    response = index_response()
    if response is None:
        raise HTTPException(status_code=404)
    return response
