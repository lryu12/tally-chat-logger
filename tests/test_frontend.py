import pytest
from fastapi.testclient import TestClient

from tally_chat_logger.app import app

SECRET_TEXT = "TOP-SECRET-NOT-AN-ASSET"


@pytest.fixture
def dist(tmp_path, monkeypatch):
    """A built front end, plus a file outside assets/ that must never be served."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Tally app</title>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('app')")
    (tmp_path / "assets" / "index-abc123.css").write_text("body{color:red}")
    (tmp_path / "assets" / "sora-abc123.woff2").write_bytes(b"wOF2")
    (tmp_path / "secret.txt").write_text(SECRET_TEXT)
    monkeypatch.setenv("WEB_DIST", str(tmp_path))
    return tmp_path


@pytest.fixture
def client():
    return TestClient(app)


# --- the app page ---


def test_the_root_serves_the_app_with_a_strict_policy(client, dist):
    response = client.get("/")

    assert response.status_code == 200
    assert "Tally app" in response.text
    assert response.headers["content-type"].startswith("text/html")
    policy = response.headers["content-security-policy"]
    for directive in (
        "default-src 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
    ):
        assert directive in policy
    assert "unsafe-eval" not in policy and "script-src" not in policy.replace(
        "default-src", ""
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("path", ["/runs", "/lifts", "/lifts/bench_press", "/a/b/c"])
def test_any_page_path_gets_the_app_so_a_refresh_keeps_working(client, dist, path):
    response = client.get(path)

    assert response.status_code == 200
    assert "Tally app" in response.text


# --- assets ---


def test_assets_are_served_with_a_long_cache_since_their_names_are_hashed(client, dist):
    response = client.get("/assets/index-abc123.js")

    assert response.status_code == 200
    assert response.text == "console.log('app')"
    assert "javascript" in response.headers["content-type"]
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert (
        client.get("/assets/index-abc123.css")
        .headers["content-type"]
        .startswith("text/css")
    )


def test_a_missing_asset_is_a_404_not_the_app_page(client, dist):
    response = client.get("/assets/does-not-exist.js")

    assert response.status_code == 404
    assert "Tally app" not in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/assets/../secret.txt",
        "/assets/%2e%2e/secret.txt",
        "/assets/..%2fsecret.txt",
        "/assets/%2e%2e%2fsecret.txt",
        "/assets/....//secret.txt",
        "/assets//secret.txt",
        "/assets/%2fsecret.txt",
        "/assets/..\\secret.txt",
        f"/assets/..%2f..%2f..%2f..%2f{__file__}",
    ],
)
def test_paths_cannot_escape_the_assets_folder(client, dist, path):
    response = client.get(path)

    assert SECRET_TEXT not in response.text
    assert "root:" not in response.text  # and nothing from elsewhere on the machine


def test_the_assets_folder_itself_and_its_listing_are_not_served(client, dist):
    assert client.get("/assets/").status_code == 404
    assert client.get("/assets").status_code == 404


# --- paths that belong to the server ---


@pytest.mark.parametrize(
    "path",
    ["/api/nope", "/api", "/auth/nope", "/telegram/other", "/healthz/x", "/health/x"],
)
def test_a_mistyped_server_path_is_a_404_and_never_a_web_page(client, dist, path):
    response = client.get(path)

    assert response.status_code == 404
    assert "Tally app" not in response.text


def test_the_real_server_routes_still_win_over_the_catch_all(client, dist):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert (
        client.get("/api/me").status_code == 401
    )  # a real route: the login, not a page


def test_only_get_is_answered_with_the_app(client, dist):
    assert client.post("/runs").status_code == 405
    assert client.delete("/").status_code == 405


# --- without a built front end ---


def test_without_a_build_the_root_is_the_plain_placeholder(
    client, tmp_path, monkeypatch
):
    monkeypatch.setenv("WEB_DIST", str(tmp_path / "nothing-here"))

    response = client.get("/")

    assert response.status_code == 200
    assert "Send /dashboard" in response.text


def test_without_a_build_other_pages_and_assets_are_404(client, tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_DIST", str(tmp_path / "nothing-here"))

    assert client.get("/runs").status_code == 404
    assert client.get("/assets/index.js").status_code == 404


def test_a_directory_without_an_index_counts_as_not_built(
    client, tmp_path, monkeypatch
):
    (tmp_path / "assets").mkdir()
    monkeypatch.setenv("WEB_DIST", str(tmp_path))

    assert client.get("/runs").status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "../secret.txt",
        "../../etc/passwd",
        "sub/../../secret.txt",
        "/secret.txt",
        "..",
        ".",
    ],
)
def test_the_asset_guard_itself_refuses_paths_outside_the_folder(dist, path):
    # Called directly, so no HTTP client can tidy the path before the guard sees it.
    from fastapi import HTTPException

    from tally_chat_logger.frontend import asset

    with pytest.raises(HTTPException) as refused:
        asset(path)

    assert refused.value.status_code == 404


def test_the_asset_guard_still_serves_a_file_inside_the_folder(dist):
    from tally_chat_logger.frontend import asset

    assert asset("index-abc123.js").path == dist / "assets" / "index-abc123.js"


def test_a_bundled_font_is_served_with_the_right_type(client, dist):
    response = client.get("/assets/sora-abc123.woff2")

    assert response.status_code == 200
    assert response.headers["content-type"] == "font/woff2"
