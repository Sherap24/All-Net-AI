"""Missed-shot reports, streaks by local day, orphaned files, failed raw videos, media links."""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from server.app import pipeline_adapter
from server.app import worker as worker_mod
from server.app.models import AnalysisSession, Label, User
from server.app import streaks
from server.app.routes import account
from server.tests.conftest import DEFAULT_HOOP, analyzed_session, auth, run_jobs, upload

NY = ZoneInfo("America/New_York")


def _root(client) -> Path:
    return client.app.state.storage.root


def _files(client, sid):
    root = _root(client)
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if sid in str(p))


def _queued(client, headers) -> str:
    sid = upload(client, headers).json()["id"]
    run_jobs(client)
    r = client.post(f"/api/v1/sessions/{sid}/analyze", headers=headers, json={"hoop": DEFAULT_HOOP})
    assert r.status_code == 202, r.text
    return sid


# -- missed shots -------------------------------------------------------------


def test_missed_shot_is_idempotent_and_can_be_deleted(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h)
    url = f"/api/v1/sessions/{s['id']}/missed-shot"

    def state():
        d = client.get(f"/api/v1/sessions/{s['id']}", headers=h).json()
        return d["stats"], [(r["time_s"], r["label"]) for r in d["reported_shots"]]

    replies = [client.post(url, headers=h, json={"time_s": 3.0, "label": "made"}) for _ in range(3)]
    assert [r.status_code for r in replies] == [201] * 3
    assert len({r.json()["id"] for r in replies}) == 1
    stats, reported = state()
    assert reported == [(3.0, "made")] and stats["attempts"] == 5 and stats["made"] == 3

    # Repeating it (also a moment off) changes the call; another time is another shot.
    r = client.post(url, headers=h, json={"time_s": 3.4, "label": "missed"})
    assert r.json() == {"id": replies[0].json()["id"], "time_s": 3.0, "label": "missed", "is_attempt": 1}
    client.post(url, headers=h, json={"time_s": 4.0, "label": "made"})
    assert state()[1] == [(3.0, "missed"), (4.0, "made")]

    # Delete takes only the nearest one, and repeating it is harmless.
    assert client.delete(url, headers=h, params={"time_s": 3.6}).status_code == 204
    assert state()[1] == [(3.0, "missed")]
    assert client.delete(url, headers=h, params={"time_s": 9}).status_code == 204
    assert client.delete(url, headers=h, params={"time_s": 3}).status_code == 204
    assert client.delete(url, headers=h, params={"time_s": 3}).status_code == 204
    assert state() == (s["stats"], [])
    assert client.delete(url, headers=h).status_code == 422
    assert client.delete(url, headers=h, params={"time_s": "nan"}).status_code == 422


def test_missed_shot_duplicates_from_older_versions_collapse(client, fake_pipeline):
    h = auth(client)
    s = analyzed_session(client, h)
    url = f"/api/v1/sessions/{s['id']}/missed-shot"

    def insert_three():
        with client.app.state.session_factory() as db:
            uid = db.get(AnalysisSession, s["id"]).user_id
            for _ in range(3):
                db.add(Label(user_id=uid, session_id=s["id"], kind="missed_shot", label="made",
                             time_s=3.0, label_source="app_user_missed"))
            db.commit()

    def count():
        with client.app.state.session_factory() as db:
            return db.query(Label).count()

    insert_three()
    client.post(url, headers=h, json={"time_s": 3.0, "label": "missed"})
    assert count() == 1
    client.delete(url, headers=h, params={"time_s": 3.0})
    insert_three()
    client.delete(url, headers=h, params={"time_s": 3.0})
    assert count() == 0


def test_missed_shot_parallel_posts_store_one(client, fake_pipeline):
    from concurrent.futures import ThreadPoolExecutor

    h = auth(client)
    s = analyzed_session(client, h)
    url = f"/api/v1/sessions/{s['id']}/missed-shot"
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(
            lambda _: client.post(url, headers=h, json={"time_s": 3.0, "label": "made"}).status_code,
            range(16),
        ))
    assert codes == [201] * 16
    with client.app.state.session_factory() as db:
        assert db.query(Label).count() == 1


def test_missed_shot_foreign_session_is_404(client, fake_pipeline):
    h = auth(client)
    other = auth(client, email="other@example.com")
    s = analyzed_session(client, h)
    url = f"/api/v1/sessions/{s['id']}/missed-shot"
    client.post(url, headers=h, json={"time_s": 3.0, "label": "made"})
    assert client.post(url, headers=other, json={"time_s": 3.0, "label": "missed"}).status_code == 404
    assert client.delete(url, headers=other, params={"time_s": 3.0}).status_code == 404
    assert client.delete(url, params={"time_s": 3.0}).status_code == 401
    d = client.get(f"/api/v1/sessions/{s['id']}", headers=h).json()
    assert [r["label"] for r in d["reported_shots"]] == ["made"]


# -- streak -------------------------------------------------------------------


@pytest.fixture
def streak(client, fake_pipeline, monkeypatch):
    """``streak(now, *local_times, tz=...)`` -> streak_days with one session at each time.

    The fake pipeline finds 4 shots a session, so these tests let one attempt keep the streak: they are about
    local days. The 10-shot rule itself is tested in test_streaks.py and below.
    """
    h = auth(client)
    monkeypatch.setattr(streaks, "KEEP_SHOTS", 1)

    def run(now, *times, tz="America/New_York"):
        for when in times:
            sid = analyzed_session(client, h)["id"]
            with client.app.state.session_factory() as db:
                db.get(AnalysisSession, sid).created_at = when.astimezone(timezone.utc)
                db.commit()
        with monkeypatch.context() as m:
            m.setattr(account, "utcnow", lambda: now.astimezone(timezone.utc))
            r = client.get("/api/v1/me/summary", headers=h, params={} if tz is None else {"tz": tz})
        assert r.status_code == 200, r.text
        return r.json()["streak_days"]

    run.client, run.headers = client, h
    return run


def test_streak_uses_the_players_days(streak):
    monday = datetime(2026, 12, 14, 20, 0, tzinfo=NY)  # already Tuesday in UTC
    tuesday = datetime(2026, 12, 15, 10, 0, tzinfo=NY)
    noon = datetime(2026, 12, 15, 12, 0, tzinfo=NY)
    assert streak(noon, monday, tuesday) == 2
    # Missing or invalid zones mean UTC (what older apps get), never an error.
    for tz in (None, "", "Mars/Base", "../../etc/passwd", "/etc/passwd", "America", "a\x00b",
               "é", "A/" * 5000, "America/New_York" + " " * 100):
        assert streak(noon, tz=tz) == 1, tz


@pytest.mark.parametrize("now, times", [
    # 8 March 2026 has 23 hours, 1 November 2026 has 25: sessions right next to midnight.
    ((2026, 3, 9, 0, 30), [(2026, 3, 7, 23, 30), (2026, 3, 8, 23, 30), (2026, 3, 9, 0, 10)]),
    ((2026, 11, 2, 23, 50), [(2026, 10, 31, 0, 5), (2026, 11, 1, 23, 30), (2026, 11, 2, 23, 45)]),
])
def test_streak_across_daylight_saving_changes(streak, now, times):
    assert streak(datetime(*now, tzinfo=NY), *[datetime(*t, tzinfo=NY) for t in times]) == 3


def test_a_short_session_does_not_keep_the_streak(streak, monkeypatch):
    now = datetime(2026, 12, 15, 12, 0, tzinfo=NY)
    assert streak(now, datetime(2026, 12, 14, 12, 0, tzinfo=NY), now) == 2
    monkeypatch.setattr(streaks, "KEEP_SHOTS", 10)
    r = streak.client.get("/api/v1/me/summary", headers=streak.headers, params={"goal": "30"})
    assert r.json()["streak_days"] == 0 and r.json()["rest_days"] == 0
    assert r.json()["streak_kept_today"] is False


def test_streak_ignores_days_without_an_attempt(streak):
    c, h = streak.client, streak.headers
    now = datetime(2026, 12, 15, 12, 0, tzinfo=NY)
    assert streak(now, datetime(2026, 12, 14, 12, 0, tzinfo=NY), now) == 2
    sid = c.get("/api/v1/sessions", headers=h).json()["sessions"][0]["id"]
    for shot in (1, 2, 3, 4):
        c.put(f"/api/v1/sessions/{sid}/shots/{shot}/correction", headers=h, json={"label": "not_a_shot"})
    assert streak(now) == 1
    # A shot the player reports is an attempt.
    c.post(f"/api/v1/sessions/{sid}/missed-shot", headers=h, json={"time_s": 3, "label": "made"})
    assert streak(now) == 2


# -- files of deleted sessions --------------------------------------------------


@pytest.mark.parametrize("what", ["account", "session"])
def test_delete_while_publishing_then_error_leaves_no_files(pro_client, fake_pipeline, monkeypatch, what):
    c = pro_client
    h = auth(c, consent_training=True)
    sid = _queued(c, h)
    calls = []

    def transcode(src, dest, timeout_s=0):
        calls.append(src)
        if len(calls) == 2:
            url = "/api/v1/me" if what == "account" else f"/api/v1/sessions/{sid}"
            assert c.delete(url, headers=h).status_code == 204
        if len(calls) == 4:
            raise worker_mod.JobTimeout("too slow")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
        return True

    monkeypatch.setattr(worker_mod, "to_browser_mp4", transcode)
    run_jobs(c)
    assert len(calls) == 4
    assert _files(c, sid) == []


def test_sweep_removes_orphans_but_never_live_sessions(client, fake_pipeline):
    h = auth(client, consent_training=True)
    live = analyzed_session(client, h)["id"]
    before = _files(client, live)
    assert any(f.startswith("training") for f in before)
    root = _root(client)
    old = "11111111-1111-4111-8111-111111111111"
    fresh = "22222222-2222-4222-8222-222222222222"  # e.g. an upload whose row is not committed yet
    for sid in (old, fresh):
        for top in ("sessions", "training"):
            (root / top / sid / "media").mkdir(parents=True)
            (root / top / sid / "media" / "x.mp4").write_bytes(b"x")
    (root / "sessions" / "keep-me").mkdir()
    for d in [p for top in ("sessions", "training") for p in (root / top).iterdir() if p.name != fresh]:
        os.utime(d, (0, 0))
    assert client.app.state.worker.sweep()["orphans_removed"] == 2
    assert _files(client, old) == []
    assert _files(client, fresh) and (root / "sessions" / "keep-me").is_dir()
    assert _files(client, live) == before

    # An empty database next to a full storage folder is a configuration mistake.
    with client.app.state.session_factory() as db:
        db.query(User).delete()
        db.commit()
    os.utime(root / "sessions" / live, (0, 0))
    assert client.app.state.worker.sweep()["orphans_removed"] == 0
    assert _files(client, live) == before


# -- raw video of failed jobs ----------------------------------------------------


def _boom(*a, **k):
    raise RuntimeError("out of memory")


@pytest.mark.parametrize("stage", ["preview", "analysis"])
def test_failed_job_deletes_the_raw_video(client, fake_pipeline, monkeypatch, stage):
    h = auth(client)
    monkeypatch.setattr(pipeline_adapter, f"run_{stage}", _boom)
    if stage == "preview":
        sid = upload(client, h).json()["id"]
    else:
        sid = _queued(client, h)
    run_jobs(client)
    assert client.get(f"/api/v1/sessions/{sid}", headers=h).json()["status"] == "failed"
    assert not (_root(client) / "sessions" / sid / "raw").exists()
    r = client.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": None})
    assert r.status_code == 409


def test_failed_job_keeps_the_raw_video_with_training_consent(client, fake_pipeline, monkeypatch):
    h = auth(client, consent_training=True)
    monkeypatch.setattr(pipeline_adapter, "run_analysis", _boom)
    sid = _queued(client, h)
    run_jobs(client)
    raw = _root(client) / "sessions" / sid / "raw"
    assert any(raw.iterdir())
    assert client.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": None}).status_code == 202
    run_jobs(client)
    # Withdrawing consent removes it at once.
    client.patch("/api/v1/me", headers=h, json={"consent_training": False})
    assert not raw.exists()


# -- media links behind a proxy ----------------------------------------------------


def test_media_links_use_public_base_url_not_forwarded_headers(make_client, fake_pipeline):
    fwd = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": "evil.example"}
    c = make_client()
    h = auth(c)
    s = analyzed_session(c, h)
    d = c.get(f"/api/v1/sessions/{s['id']}", headers={**h, **fwd}).json()
    assert d["thumbnail_url"].startswith("http://testserver/")
    c2 = make_client(public_base_url="https://x.trycloudflare.com/")
    d = c2.get(f"/api/v1/sessions/{s['id']}", headers=h).json()
    assert d["thumbnail_url"].startswith("https://x.trycloudflare.com/api/v1/media/")


# -- scratch copies of footage ----------------------------------------------------


def test_sweep_removes_scratch_folders_of_killed_jobs(client):
    worker = client.app.state.worker
    jobs = _root(client) / "tmp" / "jobs"
    for name in ("analysis-dead", "analysis-running"):
        (jobs / name).mkdir(parents=True)
        (jobs / name / "annotated_video.mp4").write_bytes(b"x")
    os.utime(jobs / "analysis-dead", (0, 0))
    worker.sweep()
    assert [p.name for p in jobs.iterdir()] == ["analysis-running"]
    # At start-up of the only worker, nothing can be running.
    worker.remove_dead_jobs(all_jobs=True)
    assert list(jobs.iterdir()) == []


def test_sweep_deletes_an_original_kept_after_consent_was_withdrawn(client, fake_pipeline):
    h = auth(client, consent_training=True)
    sid = analyzed_session(client, h)["id"]
    with client.app.state.session_factory() as db:
        db.query(User).update({"consent_training": False})  # lands between the move and the commit
        db.commit()
    assert any(f.startswith("training") for f in _files(client, sid))
    client.app.state.worker.sweep()
    assert not any(f.startswith("training") for f in _files(client, sid))
    s = client.get(f"/api/v1/sessions/{sid}", headers=h).json()
    assert s["status"] == "done" and s["raw_video_retained"] is False


def test_parallel_uploads_cannot_pass_the_pending_limit(make_client, fake_pipeline, monkeypatch):
    c = make_client()
    h = auth(c)
    limit = c.get("/api/v1/me/limits", headers=h).json()
    n = 8
    barrier = threading.Barrier(n)
    probe = pipeline_adapter.probe_video

    def together(path):
        barrier.wait(20)  # everyone has passed the first check
        return probe(path)

    monkeypatch.setattr(pipeline_adapter, "probe_video", together)
    with ThreadPoolExecutor(n) as pool:
        codes = [r.status_code for r in pool.map(lambda _: upload(c, h), range(n))]
    accepted = codes.count(201)
    assert 1 <= accepted < n and all(code in (201, 409, 413, 429) for code in codes), (codes, limit)
    assert c.get("/api/v1/me/limits", headers=h).json() != limit


def test_database_errors_do_not_carry_personal_data(client):
    with client.app.state.session_factory() as db:
        with pytest.raises(Exception) as err:
            db.execute(text("INSERT INTO nope (email) VALUES (:e)"), {"e": "sam@example.com"})
    assert "sam@example.com" not in str(err.value)
