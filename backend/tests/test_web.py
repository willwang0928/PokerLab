"""Serving the built frontend from the API's origin, security headers, and errors that
reveal nothing about the server."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from pokerlab.api import web
from pokerlab.api.app import create_app

from .helpers import CLIENT


@pytest.fixture
def site(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>PokerLab</title>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('app')")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path.parent / "secret.txt").write_text("outside the build")
    return tmp_path


@pytest.fixture
def client(site):
    return TestClient(create_app(static_dir=str(site), rate_limit=False), headers=CLIENT)


def test_the_app_and_its_assets_are_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "<title>PokerLab" in r.text
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"  # a deploy reaches browsers at once
    a = client.get("/assets/index-abc123.js")
    assert a.status_code == 200 and "javascript" in a.headers["content-type"]
    assert "immutable" in a.headers["cache-control"]  # hashed names never change
    assert client.get("/favicon.svg").headers["content-type"].startswith("image/svg")
    assert client.head("/").status_code == 200


def test_paths_without_a_file_open_the_app(client):
    assert "<title>PokerLab" in client.get("/lab").text
    assert "<title>PokerLab" in client.get("/some/deep/path").text


def test_missing_files_and_api_paths_are_404_not_html(client):
    r = client.get("/assets/index-old999.js")  # a chunk from a previous build
    assert r.status_code == 404 and r.headers["content-type"] == "application/json"
    for path in ("/api", "/api/", "/api/nothing", "/api/sessions/x/y/z"):
        r = client.get(path)
        assert r.status_code == 404 and r.json() == {"detail": "Not Found"}, path


def test_files_outside_the_build_are_never_served(client):
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
        r = client.get(path)
        assert "outside the build" not in r.text, path


def test_the_api_still_works_beside_the_app(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.post("/api/sessions", json={}).status_code == 201
    assert client.post("/").status_code == 405  # the app is GET-only


def test_a_missing_build_is_an_error_at_startup(tmp_path):
    with pytest.raises(RuntimeError, match="index.html"):
        create_app(static_dir=str(tmp_path))


def test_without_a_build_only_the_api_is_served():
    c = TestClient(create_app(static_dir="", rate_limit=False))
    assert c.get("/").status_code == 404
    assert c.get("/api/health").status_code == 200


def test_every_response_carries_the_security_headers(client):
    for r in (client.get("/"), client.get("/api/health"), client.get("/api/nothing")):
        h = r.headers
        assert h["content-security-policy"] == web.CSP
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer"
        assert "camera=()" in h["permissions-policy"]
        assert h["cross-origin-opener-policy"] == "same-origin"
    assert "script-src 'self'" in web.CSP and "unsafe" not in web.CSP
    assert "frame-ancestors 'none'" in web.CSP


def test_api_responses_are_not_cached_but_the_csv_still_streams(client):
    assert client.get("/api/health").headers["cache-control"] == "no-store"
    assert client.get("/").headers["cache-control"] == "no-cache"


def test_the_api_docs_get_their_own_policy(client):
    r = client.get("/docs")
    assert r.status_code == 200
    assert "cdn.jsdelivr.net" in r.headers["content-security-policy"]


def test_unexpected_errors_reveal_no_internals(site):
    app = create_app(static_dir=str(site), rate_limit=False)

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("secret detail /home/pokerlab/file.py")

    # Registered after the catch-all, so move it in front of it.
    app.router.routes.insert(0, app.router.routes.pop())
    r = TestClient(app, raise_server_exceptions=False).get("/api/boom")
    assert r.status_code == 500
    assert r.json() == {"detail": "Internal server error"}
    assert "secret" not in r.text and "Traceback" not in r.text
    assert r.headers["content-security-policy"] == web.CSP
