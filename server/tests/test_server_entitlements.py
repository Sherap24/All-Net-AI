from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from server.app import entitlements as ent
from server.tests.conftest import analyzed_session, auth


@pytest.fixture(autouse=True)
def _reset():
    yield
    ent.configure(True)


def user(**kw):
    return SimpleNamespace(plan_override=kw.get("plan_override"), trial_ends_at=kw.get("trial_ends_at"))


def test_resolve_plan_rules():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ent.configure(False)
    assert ent.resolve_plan(user(), now) == ("free", "free")
    assert ent.resolve_plan(user(plan_override="pro"), now) == ("pro", "override")
    assert ent.resolve_plan(user(trial_ends_at=now + timedelta(days=1)), now) == ("pro", "trial")
    assert ent.resolve_plan(user(trial_ends_at=now - timedelta(days=1)), now) == ("free", "free")
    # Naive datetimes (SQLite) are treated as UTC.
    naive = (now + timedelta(hours=1)).replace(tzinfo=None)
    assert ent.resolve_plan(user(trial_ends_at=naive), now)[0] == "pro"
    ent.configure(True)
    assert ent.resolve_plan(user(), now) == ("pro", "beta")
    assert ent.resolve_plan(user(plan_override="pro"), now) == ("pro", "override")


def test_has_feature_table():
    ent.configure(False)
    free = user()
    assert ent.has_feature(free, "upload_analysis") and ent.has_feature(free, "basic_insights")
    for key in ("form_metrics", "trends", "shot_clips", "advanced_insights"):
        assert not ent.has_feature(free, key)
        assert ent.has_feature(user(plan_override="pro"), key)
    with pytest.raises(KeyError):
        ent.has_feature(free, "nope")


def test_meta_plans(client):
    body = client.get("/api/v1/meta/plans").json()
    assert body["beta_all_pro"] is False
    free = next(p for p in body["plans"] if p["id"] == "free")
    pro = next(p for p in body["plans"] if p["id"] == "pro")
    assert "trends" not in free["features"] and "trends" in pro["features"]


def test_free_user_session_is_gated(client, fake_pipeline):
    h = auth(client)
    me = client.get("/api/v1/me", headers=h).json()
    assert me["plan"] == "free" and me["entitlements"]["form_metrics"] is False
    s = analyzed_session(client, h)
    assert s["status"] == "done"
    assert s["annotated_video_url"] is None
    assert set(s["locked_features"]) == {"form_metrics", "trends", "shot_clips", "advanced_insights"}
    for shot in s["shots"]:
        assert shot["form"] is None and shot["clip_url"] is None
        assert shot["thumbnail_url"]  # thumbnails are free
    assert all(i["tier"] == "basic" for i in s["insights"])
    r = client.get("/api/v1/trends", headers=h)
    assert r.status_code == 403
    assert r.json() == {
        "detail": r.json()["detail"], "code": "pro_required", "feature": "trends"
    }
    # Free summary still works.
    summ = client.get("/api/v1/me/summary", headers=h).json()
    assert summ["sessions"] == 1 and summ["attempts"] == 4
    # 4 attempts in a session are not enough to keep a streak (10 are).
    assert summ["streak_days"] == 0 and summ["rest_days"] == 0 and summ["best_streak"] == 0


def test_pro_user_session_has_pro_fields(pro_client, fake_pipeline):
    h = auth(pro_client)
    assert pro_client.get("/api/v1/me", headers=h).json()["plan_source"] == "beta"
    s = analyzed_session(pro_client, h)
    assert s["locked_features"] == []
    assert s["annotated_video_url"] and "?t=" in s["annotated_video_url"]
    shot1 = s["shots"][0]
    assert shot1["clip_url"].endswith(shot1["clip_url"].split("/")[-1])
    assert shot1["form"]["elbow_angle_deg"] == 150.0
    assert s["shots"][1]["form"]["elbow_angle_deg"] is None  # NaN -> null, never 0
    assert s["shots"][3]["form"]["feedback_tags"] == ["a", "b"]
    assert any(i["tier"] == "advanced" for i in s["insights"])
    r = pro_client.get("/api/v1/trends?limit=5", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert len(body["points"]) == 1 and body["totals"]["sessions"] == 1
    assert body["totals"]["made"] == 2 and body["totals"]["make_pct"] == pytest.approx(66.7)


def test_override_makes_free_server_user_pro(client, fake_pipeline):
    h = auth(client)
    from server.app.models import User

    with client.app.state.session_factory() as db:
        u = db.query(User).one()
        u.plan_override = "pro"
        db.commit()
    me = client.get("/api/v1/me", headers=h).json()
    assert me["plan"] == "pro" and me["plan_source"] == "override"
    assert client.get("/api/v1/trends", headers=h).status_code == 200


def test_trial_days_setting(make_client):
    c = make_client(trial_days=14)
    h = auth(c)
    me = c.get("/api/v1/me", headers=h).json()
    assert me["plan"] == "pro" and me["plan_source"] == "trial" and me["trial_ends_at"]
