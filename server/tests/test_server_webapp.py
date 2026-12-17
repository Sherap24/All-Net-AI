"""The PWA (Expo web export) served by the API container at "/" (WEB_DIST_DIR)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from server.app.http_guards import API_CSP
from server.app.webapp import WEB_CSP

REPO = Path(__file__).resolve().parents[2]
INDEX = """<!doctype html><html><head><title>All Net AI</title>
<link rel="manifest" href="/manifest.json" /></head>
<body><div id="root"></div>
<script src="/_expo/static/js/web/entry-abc123.js" defer></script></body></html>"""


@pytest.fixture
def web_dist(tmp_path):
    root = tmp_path / "dist"
    (root / "_expo/static/js/web").mkdir(parents=True)
    (root / "icons").mkdir()
    (root / "index.html").write_text(INDEX)
    (root / "_expo/static/js/web/entry-abc123.js").write_text("console.log('app')")
    (root / "manifest.json").write_text('{"name": "All Net AI"}')
    (root / "icons/icon-192.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "secret.txt").write_text("outside the export")
    return root


@pytest.fixture
def web_client(make_client, web_dist):
    return make_client(web_dist_dir=str(web_dist))


def test_index_served_with_web_csp(web_client):
    r = web_client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "<title>All Net AI</title>" in r.text
    assert r.headers["content-security-policy"] == WEB_CSP
    assert "script-src 'self'" in WEB_CSP and "unsafe-eval" not in WEB_CSP
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "camera=(self)" in r.headers["permissions-policy"]


def test_hashed_asset_long_cache(web_client):
    r = web_client.get("/_expo/static/js/web/entry-abc123.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
    assert r.text == "console.log('app')"
    assert "immutable" in r.headers["cache-control"]
    assert "max-age=31536000" in r.headers["cache-control"]
    head = web_client.head("/_expo/static/js/web/entry-abc123.js")
    assert head.status_code == 200


def test_manifest_and_icons(web_client):
    r = web_client.get("/manifest.json")
    assert r.status_code == 200 and r.json()["name"] == "All Net AI"
    assert r.headers["cache-control"] == "no-cache"
    icon = web_client.get("/icons/icon-192.png")
    assert icon.status_code == 200 and icon.headers["content-type"] == "image/png"


def test_spa_fallback_for_app_routes(web_client):
    for path in ("/session/abc/hoop", "/trends", "/login", "/session/abc/"):
        r = web_client.get(path)
        assert r.status_code == 200, path
        assert '<div id="root">' in r.text
        assert r.headers["content-security-policy"] == WEB_CSP
        assert r.headers["cache-control"] == "no-cache"


def test_missing_assets_are_404_not_index(web_client):
    for path in ("/_expo/static/js/web/gone-000.js", "/icons/nope.png", "/robots.txt"):
        r = web_client.get(path)
        assert r.status_code == 404, path
        assert r.headers["content-type"].startswith("application/json")


def test_api_404_stays_json_with_api_headers(web_client):
    for method, path in (("GET", "/api/v1/nope"), ("POST", "/api/v1/nope"), ("GET", "/api"), ("DELETE", "/api/v2/x")):
        r = web_client.request(method, path)
        assert r.status_code == 404, (method, path)
        assert r.headers["content-type"].startswith("application/json")
        assert r.json()["detail"] == "Not Found"
        assert r.headers["content-security-policy"] == API_CSP
        assert r.headers["cache-control"] == "no-store"
    # Real API routes and /health are untouched by the catch-all.
    h = web_client.get("/health")
    assert h.json() == {"status": "ok"}
    assert h.headers["content-security-policy"] == API_CSP
    r = web_client.get("/api/v1/me")
    assert r.status_code == 401
    assert r.headers["content-security-policy"] == API_CSP
    assert web_client.get("/api/v1/health").status_code in (200, 404)


def test_csp_differs_between_app_and_api(web_client):
    app_csp = web_client.get("/").headers["content-security-policy"]
    api_csp = web_client.get("/api/v1/me").headers["content-security-policy"]
    assert app_csp != api_csp
    assert "default-src 'none'" in api_csp and "sandbox" in api_csp
    assert "sandbox" not in app_csp


def test_non_get_on_app_paths(web_client):
    assert web_client.post("/session/abc/hoop").status_code == 405


def test_path_traversal_blocked(web_client):
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/_expo/..%2f..%2fsecret.txt"):
        r = web_client.get(path)
        assert "outside the export" not in r.text, path


def test_no_web_app_without_dist(make_client, tmp_path):
    c = make_client()
    assert c.get("/").status_code == 404
    c2 = make_client(web_dist_dir=str(tmp_path / "missing"))
    assert c2.get("/").status_code == 404


def test_real_export_has_no_inline_scripts():
    """The CSP has script-src 'self' only: the exported index.html must not
    carry inline <script> blocks (checks mobile/dist when it has been built)."""
    index = REPO / "mobile" / "dist" / "index.html"
    if not index.is_file():
        pytest.skip("mobile/dist not built (npx expo export -p web)")
    html = index.read_text()
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, flags=re.S | re.I)
    assert scripts, "expected the bundle <script src> tags"
    for attrs, body in scripts:
        assert "src=" in attrs and not body.strip(), f"inline script: {body[:80]!r}"
    assert re.search(r'<link rel="manifest" href="/manifest.json"', html)
