from __future__ import annotations

import time
from pathlib import Path

import pytest

from server.app.models import AnalysisSession, Label, User
from server.app.results import compute_stats, longest_make_streak, plain_reason
from server.tests.conftest import analyzed_session, auth, run_jobs, upload


def _storage_root(client) -> Path:
    return client.app.state.storage.root


def test_lifecycle_confirmed_hoop(pro_client, fake_pipeline):
    c = pro_client
    h = auth(c)
    r = upload(c, h, title="Tuesday", camera_position="side", orientation="landscape", notes="n")
    assert r.status_code == 201
    s = r.json()
    assert s["status"] == "uploaded" and s["stats"] is None and s["shots"] == []
    sid = s["id"]
    assert c.get(f"/api/v1/sessions/{sid}/preview", headers=h).status_code == 409
    # Analyze before preview is a conflict.
    assert c.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": None}).status_code == 409

    assert run_jobs(c) == 1
    pv = c.get(f"/api/v1/sessions/{sid}/preview", headers=h).json()
    assert pv["frame_w"] == 320 and pv["frame_h"] == 240 and pv["fps"] == 30.0
    assert pv["proposed_hoop"]["x1"] == 200.0 and pv["proposal_reason"]
    assert c.get(pv["frame_url"].split("testserver")[-1]).status_code == 200
    assert c.get(f"/api/v1/sessions/{sid}", headers=h).json()["status"] == "preview_ready"

    # Invalid box -> 422 with the validator message.
    bad = c.post(f"/api/v1/sessions/{sid}/analyze", headers=h,
                 json={"hoop": {"x1": 300, "y1": 10, "x2": 400, "y2": 50}})
    assert bad.status_code == 422 and "inside the 320x240 frame" in bad.json()["detail"]

    r = c.post(f"/api/v1/sessions/{sid}/analyze", headers=h,
               json={"hoop": {"x1": 200, "y1": 40, "x2": 240, "y2": 70}})
    assert r.status_code == 202 and r.json()["status"] == "queued"
    assert run_jobs(c) == 1
    assert fake_pipeline[-1]["hoop"] == {"x1": 200.0, "y1": 40.0, "x2": 240.0, "y2": 70.0}

    s = c.get(f"/api/v1/sessions/{sid}", headers=h).json()
    assert s["status"] == "done" and s["progress"] == 1.0 and s["error"] is None
    assert s["hoop_confirmed"] is True and s["raw_video_retained"] is False
    assert s["stats"] == {"attempts": 4, "made": 2, "missed": 1, "uncertain": 1,
                          "make_pct": 66.7, "judged": 3, "corrected": 0, "to_review": 1}
    assert [x["outcome"] for x in s["shots"]] == ["made", "missed", "uncertain", "made"]
    assert s["shots"][2]["outcome_confidence"] is None
    assert s["shots"][2]["reason"] == "Insufficient valid ball track near hoop"
    assert s["shots"][0]["release_time_s"] == 1.0
    ids = {i["id"] for i in s["insights"]}
    assert {"attempts", "make_rate", "uncertain"} <= ids
    assert all(i["evidence_level"] == "beta_estimate" for i in s["insights"])
    assert s["thumbnail_url"]
    # Raw video deleted after analysis (no training consent).
    assert not (_storage_root(c) / "sessions" / sid / "raw").exists()
    # Annotated video is H.264 when ffmpeg is available.
    assert s["analysis"]["videos_h264"] in (True, False)

    lst = c.get("/api/v1/sessions", headers=h).json()["sessions"]
    assert len(lst) == 1 and lst[0]["id"] == sid and lst[0]["stats"]["attempts"] == 4


def test_skip_hoop_keeps_uncertain(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h, hoop=None)
    assert s["hoop_confirmed"] is False
    assert s["stats"]["uncertain"] == 4 and s["stats"]["make_pct"] is None
    assert s["stats"]["judged"] == 0
    unc = next(i for i in s["insights"] if i["id"] == "uncertain")
    assert "hoop was not confirmed" in unc["text"]
    assert not any(i["id"] == "make_rate" for i in s["insights"])


def test_upload_validation(client):
    h = auth(client)
    r = client.post("/api/v1/sessions", headers=h, files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 422
    r = upload(client, h, camera_position="sky")
    assert r.status_code == 422
    big = b"0" * (5 * 1024 * 1024 + 10)
    r = upload(client, h, data=big)
    assert r.status_code == 413
    assert client.get("/api/v1/sessions", headers=h).json()["sessions"] == []


def test_preview_failure_is_readable(client, monkeypatch):
    from server.app import pipeline_adapter

    def boom(*a, **k):
        raise ValueError("Could not read this video (codec). Try exporting it as MP4")

    monkeypatch.setattr(pipeline_adapter, "run_preview", boom)
    h = auth(client)
    sid = upload(client, h).json()["id"]
    run_jobs(client)
    s = client.get(f"/api/v1/sessions/{sid}", headers=h).json()
    assert s["status"] == "failed"
    assert s["error"].startswith("Could not build the setup preview: Could not read this video")


def test_analysis_failure_is_readable(client, fake_pipeline, monkeypatch):
    from server.app import pipeline_adapter

    h = auth(client)
    sid = upload(client, h).json()["id"]
    run_jobs(client)

    def boom(*a, **k):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(pipeline_adapter, "run_analysis", boom)
    client.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": None})
    run_jobs(client)
    s = client.get(f"/api/v1/sessions/{sid}", headers=h).json()
    assert s["status"] == "failed" and s["error"] == "Analysis failed: out of memory"


def test_corrections_change_stats(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h)
    sid = s["id"]
    base = f"/api/v1/sessions/{sid}/shots"
    r = client.put(f"{base}/3/correction", headers=h, json={"label": "made", "note": "swish"})
    assert r.status_code == 200
    shot = r.json()
    assert shot["correction"] == "made" and shot["final_outcome"] == "made" and shot["outcome"] == "uncertain"
    client.put(f"{base}/2/correction", headers=h, json={"label": "not_a_shot"})
    client.put(f"{base}/1/correction", headers=h, json={"label": "cant_tell"})
    st = client.get(f"/api/v1/sessions/{sid}", headers=h).json()["stats"]
    # shot1 cant_tell -> uncertain but answered, shot2 removed, shot3 made, shot4 made
    assert st == {"attempts": 3, "made": 2, "missed": 0, "uncertain": 1,
                  "make_pct": 100.0, "judged": 2, "corrected": 3, "to_review": 0}
    # Update an existing correction (no duplicate row).
    client.put(f"{base}/1/correction", headers=h, json={"label": "missed"})
    st = client.get(f"/api/v1/sessions/{sid}", headers=h).json()["stats"]
    assert st["missed"] == 1 and st["corrected"] == 3
    assert client.delete(f"{base}/1/correction", headers=h).status_code == 204
    st = client.get(f"/api/v1/sessions/{sid}", headers=h).json()["stats"]
    assert st["corrected"] == 2 and st["made"] == 3
    assert client.put(f"{base}/99/correction", headers=h, json={"label": "made"}).status_code == 404
    assert client.put(f"{base}/1/correction", headers=h, json={"label": "maybe"}).status_code == 422

    r = client.post(f"/api/v1/sessions/{sid}/missed-shot", headers=h, json={"time_s": 4.2, "label": "missed"})
    assert r.status_code == 201
    s2 = client.get(f"/api/v1/sessions/{sid}", headers=h).json()
    assert s2["stats"]["attempts"] == 4 and s2["stats"]["missed"] == 1
    assert s2["reported_shots"][0]["time_s"] == 4.2
    assert client.post(f"/api/v1/sessions/{sid}/missed-shot", headers=h,
                       json={"time_s": 999, "label": "made"}).status_code == 422
    with client.app.state.session_factory() as db:
        sources = sorted(lab.label_source for lab in db.query(Label).all())
    assert sources == ["app_user_correction", "app_user_correction", "app_user_missed"]


def test_other_users_cannot_see_session(client, fake_pipeline):
    h1 = auth(client)
    h2 = auth(client, email="other@example.com")
    s = analyzed_session(client, h1)
    sid = s["id"]
    assert client.get(f"/api/v1/sessions/{sid}", headers=h2).status_code == 404
    assert client.delete(f"/api/v1/sessions/{sid}", headers=h2).status_code == 404
    assert client.put(f"/api/v1/sessions/{sid}/shots/1/correction", headers=h2,
                      json={"label": "made"}).status_code == 404
    assert client.get("/api/v1/sessions", headers=h2).json()["sessions"] == []


def _path(url: str) -> str:
    return url.split("testserver", 1)[1]


def test_media_token_checks(pro_client, fake_pipeline):
    c = pro_client
    h1 = auth(c)
    h2 = auth(c, email="other@example.com")
    s = analyzed_session(c, h1)
    sid = s["id"]
    thumb = _path(s["shots"][0]["thumbnail_url"])
    clip = _path(s["shots"][0]["clip_url"])
    r = c.get(thumb)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    r = c.get(clip)
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    # Range requests (needed by mobile video players).
    r = c.get(clip, headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and len(r.content) == 10

    no_token = thumb.split("?")[0]
    assert c.get(no_token).status_code == 401
    assert c.get(no_token + "?t=forged").status_code == 401
    assert c.get(no_token, headers=h1).status_code == 200  # bearer also works
    assert c.get(no_token, headers=h2).status_code == 404

    # A token for one session does not open another session's media.
    s2 = analyzed_session(c, h1)
    token1 = thumb.split("?t=")[1]
    other = f"/api/v1/media/{s2['id']}/thumbs/shot_001.jpg?t={token1}"
    assert c.get(other).status_code == 401

    # Path traversal and the raw upload are never served.
    for evil in ("../../test.db", "..%2F..%2Ftest.db", "%2e%2e/%2e%2e/test.db", "../raw/upload.mp4",
                 "/etc/passwd", "thumbs/../../artifacts/metrics.json"):
        r = c.get(f"/api/v1/media/{sid}/{evil}?t={token1}")
        assert r.status_code in (401, 404), (evil, r.status_code)


def test_media_pro_gate_for_free_user(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h)
    sid = s["id"]
    token = s["shots"][0]["thumbnail_url"].split("?t=")[1]
    r = client.get(f"/api/v1/media/{sid}/clips/shot_001.mp4?t={token}")
    assert r.status_code == 403 and r.json()["code"] == "pro_required"
    assert client.get(f"/api/v1/media/{sid}/annotated.mp4?t={token}").status_code == 403


def test_expired_media_token(make_client, fake_pipeline):
    c = make_client(media_token_ttl_s=-1)
    h = auth(c)
    s = analyzed_session(c, h)
    assert c.get(_path(s["shots"][0]["thumbnail_url"])).status_code == 401


def test_delete_session_removes_files(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h)
    sid = s["id"]
    client.put(f"/api/v1/sessions/{sid}/shots/1/correction", headers=h, json={"label": "made"})
    folder = _storage_root(client) / "sessions" / sid
    assert folder.exists()
    assert client.delete(f"/api/v1/sessions/{sid}", headers=h).status_code == 204
    assert not folder.exists()
    assert client.get(f"/api/v1/sessions/{sid}", headers=h).status_code == 404
    with client.app.state.session_factory() as db:
        assert db.query(Label).count() == 0


def test_training_consent_retains_raw_and_withdrawal_deletes(client, fake_pipeline):
    h = auth(client, consent_training=True)
    s = analyzed_session(client, h)
    sid = s["id"]
    assert s["raw_video_retained"] is True
    training = _storage_root(client) / "training" / sid
    assert any(training.iterdir())
    client.patch("/api/v1/me", headers=h, json={"consent_training": False})
    assert not training.exists()
    s = client.get(f"/api/v1/sessions/{sid}", headers=h).json()
    assert s["raw_video_retained"] is False


def test_delete_me(client, fake_pipeline):
    h = auth(client, consent_training=True)
    s = analyzed_session(client, h)
    client.post("/api/v1/events", headers=h, json={"name": "session_viewed"})
    client.put(f"/api/v1/sessions/{s['id']}/shots/1/correction", headers=h, json={"label": "made"})
    root = _storage_root(client)
    assert client.delete("/api/v1/me", headers=h).status_code == 204
    assert client.get("/api/v1/me", headers=h).status_code == 401
    assert not (root / "sessions" / s["id"]).exists()
    assert not (root / "training" / s["id"]).exists()
    with client.app.state.session_factory() as db:
        assert db.query(User).count() == 0
        assert db.query(AnalysisSession).count() == 0
        assert db.query(Label).count() == 0


def test_rerun_analysis_requires_raw_video(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h)
    r = client.post(f"/api/v1/sessions/{s['id']}/analyze", headers=h, json={"hoop": None})
    assert r.status_code == 409 and "no longer stored" in r.json()["detail"]


def test_max_frames_passed_and_partial_insight(make_client, fake_pipeline):
    c = make_client(max_frames=150)
    h = auth(c)
    s = analyzed_session(c, h)
    assert fake_pipeline[-1]["max_frames"] == 150
    assert s["analysis"]["truncated"] is True
    assert any(i["id"] == "partial_analysis" for i in s["insights"])


def test_inline_worker_thread(make_client, fake_pipeline):
    c = make_client(worker_inline=True, worker_poll_s=0.05)
    h = auth(c)
    sid = upload(c, h).json()["id"]
    deadline = time.time() + 20
    while time.time() < deadline:
        if c.get(f"/api/v1/sessions/{sid}", headers=h).json()["status"] == "preview_ready":
            break
        time.sleep(0.05)
    assert c.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": None}).status_code == 202
    while time.time() < deadline:
        s = c.get(f"/api/v1/sessions/{sid}", headers=h).json()
        if s["status"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert s["status"] == "done", s


def test_stale_claim_is_released(client, fake_pipeline):
    from datetime import timedelta

    from server.app.db import utcnow

    h = auth(client)
    sid = upload(client, h).json()["id"]
    with client.app.state.session_factory() as db:
        sess = db.get(AnalysisSession, sid)
        sess.job_claimed_at = utcnow() - timedelta(hours=2)
        sess.job_heartbeat_at = utcnow() - timedelta(hours=2)
        sess.job_worker = "dead-worker"
        db.commit()
    assert run_jobs(client) == 0
    assert client.app.state.worker.release_stale_claims() == 1
    assert run_jobs(client) == 1


# -- pure helpers ---------------------------------------------------------


def test_stats_helpers():
    shots = [{"shot_id": i, "outcome": o} for i, o in enumerate(["made", "made", "uncertain", "made"], 1)]
    st = compute_stats(shots, {}, [])
    assert st["make_pct"] == 100.0 and st["uncertain"] == 1
    assert compute_stats([], {}, [])["make_pct"] is None
    assert longest_make_streak(["made", "made", "uncertain", "made"]) == 2
    assert longest_make_streak(["made", "not_a_shot", "made"]) == 2
    assert plain_reason("uncertain: weak track", "uncertain") == "Weak track"
    assert plain_reason(float("nan"), "made") is None


@pytest.mark.parametrize("url", [
    "postgres://u:p@h:5432/db", "postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db",
])
def test_database_url_normalized(url):
    from server.app.config import normalize_database_url

    assert normalize_database_url(url).startswith("postgresql+psycopg://")
