"""Abuse and overload protection: rate limits, quotas, upload safety, IDOR,
production configuration, admin stats."""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

import pytest

from server.app import pipeline_adapter
from server.app.config import ConfigError, Settings, parse_rate
from server.app.db import utcnow
from server.app.http_guards import RedactSecretsFilter, redact
from server.app.main import create_app
from server.app.models import STATUS_PROCESSING, AnalysisSession, Event
from server.app.ratelimit import SlidingWindowLimiter, client_ip
from server.app.uploads import VideoProbe, sniff_container
from server.tests.conftest import (
    PASSWORD,
    analyzed_session,
    auth,
    make_settings,
    run_jobs,
    signup,
    tiny_mp4_bytes,
    upload,
)

STRONG_SECRET = "0123456789abcdef0123456789abcdef-strong"


def _token(headers):
    return headers["Authorization"].split(" ", 1)[1]


def _set_quota(client, plan="free", **values):
    settings = client.app.state.settings
    overrides = dict(settings.quota_overrides)
    overrides[plan] = {**overrides.get(plan, {}), **values}
    object.__setattr__(settings, "quota_overrides", overrides)


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


def test_sliding_window_limiter_unit():
    now = [1000.0]
    lim = SlidingWindowLimiter(clock=lambda: now[0])
    assert lim.hit("k", 2, 10) is None
    assert lim.hit("k", 2, 10) is None
    wait = lim.hit("k", 2, 10)
    assert wait == pytest.approx(10.0)
    now[0] += 10.01
    assert lim.hit("k", 2, 10) is None  # oldest hit slid out of the window
    assert lim.hit("other", 2, 10) is None


def test_parse_rate():
    assert parse_rate("5/hour") == (5, 3600)
    assert parse_rate("10/15min") == (10, 900)
    assert parse_rate("120/min") == (120, 60)
    with pytest.raises(ValueError):
        parse_rate("lots")


def test_signup_rate_limit_per_ip(make_client):
    c = make_client(rate_limit_enabled=True, rate_signup="2/hour")
    assert signup(c, email="a@example.com").status_code == 201
    assert signup(c, email="b@example.com").status_code == 201
    r = signup(c, email="c@example.com")
    assert r.status_code == 429
    assert r.json()["code"] == "rate_limited"
    assert int(r.headers["retry-after"]) > 0


def test_login_lockout_per_email(make_client):
    c = make_client(rate_limit_enabled=True, rate_login="3/15min")
    signup(c, email="sam@example.com")
    for _ in range(3):
        r = c.post("/api/v1/auth/login", json={"email": "sam@example.com", "password": "wrong-pass"})
        assert r.status_code == 401 and r.json()["detail"] == "Wrong email or password."
    # Locked: even the right password is refused for now.
    r = c.post("/api/v1/auth/login", json={"email": "SAM@example.com ", "password": PASSWORD})
    assert r.status_code == 429
    assert r.json()["code"] == "rate_limited" and "sign-in" in r.json()["detail"]
    assert int(r.headers["retry-after"]) > 0


def test_login_limit_per_ip(make_client):
    c = make_client(rate_limit_enabled=True, rate_login="3/15min")
    codes = [
        c.post("/api/v1/auth/login", json={"email": f"u{i}@example.com", "password": "x" * 8}).status_code
        for i in range(4)
    ]
    assert codes == [401, 401, 401, 429]


def test_unknown_and_known_email_get_same_error(client):
    signup(client, email="sam@example.com")
    a = client.post("/api/v1/auth/login", json={"email": "sam@example.com", "password": "nope-nope"})
    b = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "nope-nope"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    # Huge passwords are refused without hashing (and with the same message).
    r = client.post("/api/v1/auth/login", json={"email": "sam@example.com", "password": "x" * 2000})
    assert r.status_code == 401 and r.json() == a.json()


def test_api_rate_limit_is_per_user(make_client):
    c = make_client(rate_limit_enabled=True, rate_api="3/min")
    h1 = auth(c, email="one@example.com")
    h2 = auth(c, email="two@example.com")
    assert [c.get("/api/v1/me", headers=h1).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert c.get("/api/v1/me", headers=h2).status_code == 200
    # /health is never limited.
    assert all(c.get("/health").status_code == 200 for _ in range(5))


def test_events_rate_limit(make_client):
    c = make_client(rate_limit_enabled=True, rate_events="2/min")
    h = auth(c)
    codes = [c.post("/api/v1/events", headers=h, json={"name": "app_open"}).status_code for _ in range(3)]
    assert codes == [204, 204, 429]


def test_media_rate_limit(make_client, fake_pipeline):
    c = make_client(rate_limit_enabled=True, rate_media="2/min")
    h = auth(c)
    s = analyzed_session(c, h)
    url = s["thumbnail_url"].split("testserver")[1]
    assert [c.get(url).status_code for _ in range(3)] == [200, 200, 429]


def test_proxy_headers_only_when_trusted(make_client):
    untrusted = make_client(rate_limit_enabled=True, rate_signup="1/hour")
    assert signup(untrusted, email="a@example.com").status_code == 201
    r = untrusted.post("/api/v1/auth/signup", headers={"X-Forwarded-For": "9.9.9.9"},
                       json={"email": "b@example.com"})
    assert r.status_code == 429  # spoofed header ignored

    scope = {"client": ("10.0.0.1", 1), "headers": [(b"x-forwarded-for", b"1.1.1.1, 203.0.113.7")]}
    assert client_ip(scope, False) == "10.0.0.1"
    assert client_ip(scope, True) == "203.0.113.7"
    scope["headers"].append((b"cf-connecting-ip", b"198.51.100.4"))
    assert client_ip(scope, True) == "198.51.100.4"


# ---------------------------------------------------------------------------
# Quotas
# ---------------------------------------------------------------------------


def test_daily_upload_quota_survives_delete(client, fake_pipeline):
    _set_quota(client, uploads_per_day=2)
    h = auth(client)
    for _ in range(2):
        sid = upload(client, h).json()["id"]
        assert client.delete(f"/api/v1/sessions/{sid}", headers=h).status_code == 204
    r = upload(client, h)
    assert r.status_code == 429
    assert r.json()["code"] == "daily_upload_limit" and "tomorrow" in r.json()["detail"]
    assert int(r.headers["retry-after"]) >= 60
    chk = client.get("/api/v1/sessions/upload-check", headers=h)
    assert chk.status_code == 429


def test_pending_sessions_quota(client, fake_pipeline):
    h = auth(client)
    assert upload(client, h).status_code == 201
    assert upload(client, h).status_code == 201
    r = upload(client, h)
    assert r.status_code == 409 and r.json()["code"] == "too_many_pending"
    # Finishing one frees a slot.
    run_jobs(client)
    sid = client.get("/api/v1/sessions", headers=h).json()["sessions"][0]["id"]
    client.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": None})
    run_jobs(client)
    assert upload(client, h).status_code == 201
    limits = client.get("/api/v1/me/limits", headers=h).json()
    assert limits["limits"]["max_pending"] == 2 and limits["used"]["uploads_today"] == 3


def test_global_queue_cap_returns_server_busy(make_client, fake_pipeline):
    c = make_client(max_queue=2)
    h1 = auth(c, email="one@example.com")
    h2 = auth(c, email="two@example.com")
    assert upload(c, h1).status_code == 201
    assert upload(c, h1).status_code == 201
    r = upload(c, h2)
    assert r.status_code == 503
    assert r.json()["code"] == "server_busy" and "try again" in r.json()["detail"].lower()
    assert r.headers["retry-after"]
    assert c.get("/api/v1/sessions/upload-check", headers=h2).status_code == 503


def test_analysis_quota_and_queue_cap(make_client, fake_pipeline):
    c = make_client(max_queue=5)
    _set_quota(c, analyses_per_day=1)
    h = auth(c)
    sid1 = upload(c, h).json()["id"]
    sid2 = upload(c, h).json()["id"]
    run_jobs(c)
    assert c.post(f"/api/v1/sessions/{sid1}/analyze", headers=h, json={"hoop": None}).status_code == 202
    r = c.post(f"/api/v1/sessions/{sid2}/analyze", headers=h, json={"hoop": None})
    assert r.status_code == 429 and r.json()["code"] == "daily_analysis_limit"


def test_too_long_video_rejected(client, monkeypatch):
    monkeypatch.setattr(pipeline_adapter, "probe_video",
                        lambda p: VideoProbe(1920, 1080, 30.0, 30 * 700, 700.0))
    h = auth(client)
    r = upload(client, h)
    assert r.status_code == 422
    assert r.json()["code"] == "video_too_long" and "10 minutes" in r.json()["detail"]
    assert client.get("/api/v1/sessions", headers=h).json()["sessions"] == []
    # Rejected uploads leave no files behind.
    tmp = client.app.state.storage.root / "tmp"
    assert not tmp.exists() or not any(tmp.iterdir())


def test_real_probe_duration_and_resolution(client):
    h = auth(client)
    _set_quota(client, max_video_s=0.2)  # the tiny clip is 1 s long
    r = upload(client, h)
    assert r.status_code == 422 and r.json()["code"] == "video_too_long"
    _set_quota(client, max_video_s=600)
    object.__setattr__(client.app.state.settings, "max_video_pixels", 320 * 239)
    r = upload(client, h)
    assert r.status_code == 422 and r.json()["code"] == "video_resolution"


def test_unreadable_video_rejected(client):
    h = auth(client)
    junk = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 4096
    r = upload(client, h, data=junk)
    assert r.status_code == 422 and r.json()["code"] == "video_unreadable"


def test_storage_quota(client, fake_pipeline):
    _set_quota(client, storage_mb=0)
    h = auth(client)
    r = upload(client, h)
    assert r.status_code == 413 and r.json()["code"] == "storage_quota"


def test_frames_capped_by_duration_quota(client, fake_pipeline):
    _set_quota(client, max_video_s=2)
    h = auth(client)
    analyzed_session(client, h)
    assert fake_pipeline[-1]["max_frames"] == 61  # 2 s * 30 fps + 1


def test_pro_quotas_are_separate(make_client):
    from server.app import entitlements as ent

    free = ent.plan_quotas("free")
    pro = ent.plan_quotas("pro")
    assert free.uploads_per_day == 5 and free.max_pending == 2
    assert free.max_video_s == 600 and free.storage_mb == 2048
    assert pro.uploads_per_day >= free.uploads_per_day and pro.storage_mb >= free.storage_mb
    assert ent.plan_quotas("free", {"free": {"uploads_per_day": 9}}).uploads_per_day == 9
    # Beta testers (Pro via BETA_ALL_PRO) get the BETA_QUOTA_PLAN tier (free by default).
    c = make_client(beta_all_pro=True)
    h = auth(c)
    assert c.get("/api/v1/me/limits", headers=h).json()["limits"]["uploads_per_day"] == 5


# ---------------------------------------------------------------------------
# Upload safety
# ---------------------------------------------------------------------------


def test_oversized_upload_by_content_length(client):
    h = auth(client)
    big = b"\x00\x00\x00\x18ftypmp42" + b"0" * (7 * 1024 * 1024)
    r = upload(client, h, data=big)
    assert r.status_code == 413
    assert client.get("/api/v1/sessions", headers=h).json()["sessions"] == []


def test_oversized_upload_chunked_without_content_length(client):
    h = auth(client)
    boundary = "xyzBOUNDARY"
    head = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.mp4\"\r\n"
        "Content-Type: video/mp4\r\n\r\n"
    ).encode() + b"\x00\x00\x00\x18ftypmp42"

    def body():
        yield head
        for _ in range(8):  # 8 MB > 5 MB limit, no Content-Length
            yield b"0" * (1024 * 1024)
        yield f"\r\n--{boundary}--\r\n".encode()

    r = client.post("/api/v1/sessions", headers={**h, "Content-Type": f"multipart/form-data; boundary={boundary}"},
                    content=body())
    assert r.status_code == 413
    tmp = client.app.state.storage.root / "tmp"
    assert not tmp.exists() or not any(tmp.iterdir())


def test_bad_magic_bytes_rejected(client):
    h = auth(client)
    for data in (b"GIF89a" + b"\x00" * 100, b"RIFF\x00\x00\x00\x00AVI LIST" + b"\x00" * 100, b"<html>hi</html>"):
        r = upload(client, h, data=data)
        assert r.status_code == 422, data[:8]
        assert r.json()["code"] == "unsupported_video"


def test_sniff_container():
    assert sniff_container(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00") == ".mp4"
    assert sniff_container(b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00") == ".mov"
    assert sniff_container(b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01webm") == ".webm"
    assert sniff_container(b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01matroska") == ".mkv"
    assert sniff_container(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x00") is None


def test_raw_file_name_is_random_and_not_user_supplied(client, fake_pipeline):
    h = auth(client)
    files = {"file": ("../../etc/passwd.mp4", tiny_mp4_bytes(), "video/mp4")}
    r = client.post("/api/v1/sessions", headers=h, files=files)
    assert r.status_code == 201
    with client.app.state.session_factory() as db:
        sess = db.get(AnalysisSession, r.json()["id"])
        assert sess.raw_key.startswith(f"sessions/{sess.id}/raw/")
        assert "passwd" not in sess.raw_key and ".." not in sess.raw_key
        assert "/" not in sess.original_filename


def test_text_field_lengths(client, fake_pipeline):
    h = auth(client)
    assert upload(client, h, title="t" * 121).status_code == 422
    assert upload(client, h, notes="n" * 501).status_code == 422
    s = analyzed_session(client, h, notes="n" * 500)
    r = client.put(f"/api/v1/sessions/{s['id']}/shots/1/correction", headers=h,
                   json={"label": "made", "note": "x" * 501})
    assert r.status_code == 422
    assert client.patch("/api/v1/me", headers=h, json={"display_name": "d" * 61}).status_code == 422


def test_json_body_size_guard(client):
    h = auth(client)
    r = client.patch("/api/v1/me", headers=h, json={"display_name": "x" * (70 * 1024)})
    assert r.status_code == 413


def test_events_allowlist_and_props_size(client):
    h = auth(client)
    assert client.post("/api/v1/events", headers=h, json={"name": "app_open", "props": {"a": 1}}).status_code == 204
    assert client.post("/api/v1/events", headers=h, json={"name": "drop_tables"}).status_code == 422
    r = client.post("/api/v1/events", headers=h, json={"name": "app_open", "props": {"x": "y" * 2100}})
    assert r.status_code == 422 and "2 KB" in r.json()["detail"]


# ---------------------------------------------------------------------------
# Authorization (IDOR)
# ---------------------------------------------------------------------------


def test_user_b_cannot_touch_user_a_sessions(client, fake_pipeline):
    ha = auth(client, email="a@example.com")
    hb = auth(client, email="b@example.com")
    s = analyzed_session(client, ha)
    sid = s["id"]
    base = f"/api/v1/sessions/{sid}"

    assert client.get("/api/v1/sessions", headers=hb).json()["sessions"] == []
    assert client.get(base, headers=hb).status_code == 404
    assert client.get(f"{base}/preview", headers=hb).status_code == 404
    assert client.post(f"{base}/analyze", headers=hb, json={"hoop": None}).status_code == 404
    assert client.put(f"{base}/shots/1/correction", headers=hb, json={"label": "made"}).status_code == 404
    assert client.delete(f"{base}/shots/1/correction", headers=hb).status_code == 404
    assert client.post(f"{base}/missed-shot", headers=hb, json={"time_s": 1.0, "label": "made"}).status_code == 404
    assert client.delete(base, headers=hb).status_code == 404

    # Media: B's bearer token, and A's media token used for another session.
    thumb = s["thumbnail_url"].split("testserver")[1]
    path_only = thumb.split("?")[0]
    assert client.get(path_only, headers=hb).status_code == 404
    assert client.get(path_only).status_code == 401
    sid_b = upload(client, hb).json()["id"]
    token_a = thumb.split("?t=")[1]
    assert client.get(f"/api/v1/media/{sid_b}/preview.jpg?t={token_a}").status_code == 401

    # A's data is untouched.
    after = client.get(base, headers=ha).json()
    assert after["status"] == "done" and all(x["correction"] is None for x in after["shots"])
    assert client.get(thumb).status_code == 200


def test_password_change_invalidates_old_tokens(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h)
    thumb = s["thumbnail_url"].split("testserver")[1]
    bad = client.post("/api/v1/me/password", headers=h,
                      json={"current_password": "wrong-one", "new_password": "new-password-1"})
    assert bad.status_code == 401
    r = client.post("/api/v1/me/password", headers=h,
                    json={"current_password": PASSWORD, "new_password": "new-password-1"})
    assert r.status_code == 200
    assert client.get("/api/v1/me", headers=h).status_code == 401
    assert client.get(thumb).status_code == 401  # media links die too
    h2 = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/v1/me", headers=h2).status_code == 200
    login = client.post("/api/v1/auth/login", json={"email": "sam@example.com", "password": "new-password-1"})
    assert login.status_code == 200


def test_deleted_account_token_is_dead(client):
    h = auth(client)
    assert client.delete("/api/v1/me", headers=h).status_code == 204
    assert client.get("/api/v1/me", headers=h).status_code == 401


def test_expired_token_rejected(make_client):
    c = make_client(auth_token_ttl_s=-1)
    r = signup(c)
    assert c.get("/api/v1/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 401


# ---------------------------------------------------------------------------
# Production configuration, docs, headers
# ---------------------------------------------------------------------------


def test_production_refuses_weak_or_missing_secret(tmp_path):
    for secret in ("", "test-secret", "dev-only-change-me", "short-secret", "a" * 40):
        settings = make_settings(tmp_path, env="production", secret_key=secret, cors_origins=[])
        with pytest.raises(ConfigError):
            create_app(settings)
    with pytest.raises(ConfigError):
        create_app(make_settings(tmp_path, env="production", secret_key=STRONG_SECRET, cors_origins=["*"]))
    with pytest.raises(ConfigError):
        create_app(make_settings(tmp_path, env="production", secret_key=STRONG_SECRET, cors_origins=[],
                                 admin_token="short"))


def test_from_env_production_without_secret_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'p.db'}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "st"))
    settings = Settings.from_env()
    assert settings.is_production and settings.cors_origins == [] and not settings.docs_enabled
    with pytest.raises(ConfigError):
        create_app(settings)


def test_docs_disabled_in_production(make_client):
    prod = make_client(env="production", secret_key=STRONG_SECRET, cors_origins=[])
    assert prod.get("/docs").status_code == 404
    assert prod.get("/openapi.json").status_code == 404
    assert prod.get("/health").json() == {"status": "ok"}
    assert prod.get("/health").headers.get("strict-transport-security")
    on = make_client(env="production", secret_key=STRONG_SECRET, cors_origins=[], enable_docs=True)
    assert on.get("/openapi.json").status_code == 200
    dev = make_client()
    assert dev.get("/openapi.json").status_code == 200


def test_security_headers(client, fake_pipeline):
    h = auth(client)
    r = client.get("/api/v1/me", headers=h)
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    s = analyzed_session(client, h)
    m = client.get(s["thumbnail_url"].split("testserver")[1])
    assert m.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in m.headers["content-security-policy"]


def test_cors_origins(make_client):
    c = make_client(cors_origins=["https://app.example.com"])
    ok = c.options("/api/v1/me", headers={"Origin": "https://app.example.com",
                                          "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "https://app.example.com"
    bad = c.options("/api/v1/me", headers={"Origin": "https://evil.example",
                                           "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_log_redaction():
    assert redact("GET /api/v1/media/s/a.jpg?t=abc.def-123 HTTP/1.1") == \
        "GET /api/v1/media/s/a.jpg?t=[redacted] HTTP/1.1"
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s"',
                            ("1.2.3.4", "GET", "/api/v1/media/x/y.jpg?t=SECRET&z=1"), None)
    RedactSecretsFilter().filter(rec)
    assert "SECRET" not in rec.getMessage()


# ---------------------------------------------------------------------------
# Admin stats
# ---------------------------------------------------------------------------


def test_admin_stats_auth(make_client, fake_pipeline):
    off = make_client()
    assert off.get("/api/v1/admin/stats").status_code == 404

    token = "admin-token-0123456789-abcdef"
    c = make_client(admin_token=token)
    h = auth(c)
    analyzed_session(c, h)
    c.post("/api/v1/events", headers=h, json={"name": "app_open"})
    assert c.get("/api/v1/admin/stats").status_code == 401
    assert c.get("/api/v1/admin/stats", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/api/v1/admin/stats", headers=h).status_code == 401  # a user token is not admin
    r = c.get("/api/v1/admin/stats", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    body = r.json()
    assert body["users"]["total"] == 1
    assert body["sessions"]["by_status"] == {"done": 1}
    assert body["queue"]["depth"] == 0 and body["queue"]["cap"] == 10
    assert body["events_7d"]["app_open"] == 1 and body["events_7d"]["server_upload"] == 1
    assert body["disk"]["storage_mb"] >= 0 and body["disk"]["free_mb"] > 0
    assert c.get("/api/v1/admin/stats", headers={"X-Admin-Token": token}).status_code == 200


# ---------------------------------------------------------------------------
# Worker: timeout, restart recovery, abandoned uploads
# ---------------------------------------------------------------------------


def test_job_timeout_marks_session_failed(make_client, fake_pipeline):
    c = make_client(job_timeout_s=0)
    h = auth(c)
    s = analyzed_session(c, h)
    assert s["status"] == "failed"
    assert "longer than the 0-minute limit" in s["error"]


def test_restart_requeues_then_fails_crash_loops(client, fake_pipeline):
    h = auth(client)
    sid = upload(client, h).json()["id"]
    run_jobs(client)
    client.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": None})
    worker = client.app.state.worker
    with client.app.state.session_factory() as db:
        sess = db.get(AnalysisSession, sid)
        sess.status = STATUS_PROCESSING
        sess.job_claimed_at = sess.job_heartbeat_at = utcnow()  # fresh: not stale yet
        sess.job_worker = "process-that-died"
        sess.job_attempts = 1
        db.commit()
    assert worker.release_stale_claims() == 0
    assert worker.release_stale_claims(all_claims=True) == 1
    assert client.get(f"/api/v1/sessions/{sid}", headers=h).json()["status"] == "queued"
    run_jobs(client)
    assert client.get(f"/api/v1/sessions/{sid}", headers=h).json()["status"] == "done"

    # A job that already killed the worker MAX_JOB_ATTEMPTS times is failed.
    sid2 = upload(client, h).json()["id"]
    with client.app.state.session_factory() as db:
        db.get(AnalysisSession, sid2).job_attempts = 2
        db.commit()
    run_jobs(client)
    s2 = client.get(f"/api/v1/sessions/{sid2}", headers=h).json()
    assert s2["status"] == "failed" and "restarted" in s2["error"]


def test_overdue_job_watchdog(client, fake_pipeline):
    h = auth(client)
    sid = upload(client, h).json()["id"]
    with client.app.state.session_factory() as db:
        sess = db.get(AnalysisSession, sid)
        sess.status = STATUS_PROCESSING
        sess.job_claimed_at = sess.job_heartbeat_at = utcnow()
        sess.job_started_at = utcnow() - timedelta(hours=2)
        sess.job_worker = "hung"
        db.commit()
    assert client.app.state.worker.fail_overdue_jobs() == 1
    assert client.get(f"/api/v1/sessions/{sid}", headers=h).json()["status"] == "failed"


def test_sweep_expires_abandoned_uploads(client, fake_pipeline):
    h = auth(client)
    sid = upload(client, h).json()["id"]
    run_jobs(client)  # preview_ready
    fresh = upload(client, h).json()["id"]
    root: Path = client.app.state.storage.root
    with client.app.state.session_factory() as db:
        db.get(AnalysisSession, sid).created_at = utcnow() - timedelta(hours=30)
        db.commit()
    stale_tmp = root / "tmp" / "up-old.part"
    stale_tmp.parent.mkdir(parents=True, exist_ok=True)
    stale_tmp.write_bytes(b"x")
    import os

    os.utime(stale_tmp, (0, 0))
    out = client.app.state.worker.sweep()
    assert out["expired"] == 1 and out["tmp_removed"] == 1
    s = client.get(f"/api/v1/sessions/{sid}", headers=h).json()
    assert s["status"] == "failed" and "expired" in s["error"]
    assert not (root / "sessions" / sid / "raw").exists()
    assert (root / "sessions" / fresh / "raw").exists()
    assert client.get(f"/api/v1/sessions/{fresh}", headers=h).json()["status"] == "uploaded"


def test_usage_events_are_recorded(client, fake_pipeline):
    h = auth(client)
    analyzed_session(client, h)
    with client.app.state.session_factory() as db:
        names = sorted(e.name for e in db.query(Event).all())
    assert names == ["server_analysis", "server_upload"]
