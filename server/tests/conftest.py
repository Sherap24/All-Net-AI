from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Dict, Optional

import cv2
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from server.app import entitlements, pipeline_adapter  # noqa: E402
from server.app.config import Settings  # noqa: E402
from server.app.main import create_app  # noqa: E402

PASSWORD = "correct-horse-1"


def pytest_collection_modifyitems(config, items):
    markexpr = config.getoption("-m") or ""
    if "slow" in markexpr or os.environ.get("RUN_SLOW") == "1":
        return
    skip = pytest.mark.skip(reason="slow test: run with -m slow or RUN_SLOW=1")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


def make_settings(tmp_path: Path, **overrides) -> Settings:
    base = dict(
        # TEST_DATABASE_URL runs the suite against Postgres (tables are reset per test).
        database_url=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}",
        storage_dir=tmp_path / "storage",
        secret_key="test-secret",
        beta_all_pro=False,
        worker_inline=False,
        trial_days=0,
        max_upload_mb=5,
        # Limits are exercised in test_server_security.py with small values.
        rate_limit_enabled=False,
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def make_client(tmp_path):
    clients = []

    def _make(**overrides) -> TestClient:
        settings = make_settings(tmp_path, **overrides)
        if os.environ.get("TEST_DATABASE_URL") and not clients:
            from server.app.db import Base, init_db, make_engine

            engine = make_engine(settings.database_url)
            init_db(engine)
            Base.metadata.drop_all(engine)
            engine.dispose()
        app = create_app(settings)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)
        c.app.state.engine.dispose()
    entitlements.configure(True)


@pytest.fixture
def client(make_client):
    """Free-plan server (BETA_ALL_PRO=false), synchronous worker."""
    return make_client()


@pytest.fixture
def pro_client(make_client):
    return make_client(beta_all_pro=True)


def signup(client, email="sam@example.com", birth_year=2000, consent_training=False, **extra):
    body = {
        "email": email,
        "password": PASSWORD,
        "display_name": "Sam",
        "birth_year": birth_year,
        "consent_analysis": True,
        "consent_training": consent_training,
    }
    body.update(extra)
    return client.post("/api/v1/auth/signup", json=body)


def auth(client, **kw) -> Dict[str, str]:
    r = signup(client, **kw)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ---------------------------------------------------------------------------
# Fake pipeline (fast): writes the same artifact files the real one does.
# ---------------------------------------------------------------------------

FRAME_W, FRAME_H = 320, 240


def _tiny_mp4(path: Path, frames: int = 6) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (FRAME_W, FRAME_H))
    for i in range(frames):
        img = np.full((FRAME_H, FRAME_W, 3), 40 + i * 20, dtype=np.uint8)
        w.write(img)
    w.release()
    return path


def fake_run_preview(video_path: Path, frame_dest: Path):
    frame_dest.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(frame_dest), np.zeros((FRAME_H, FRAME_W, 3), dtype=np.uint8))
    return {
        "video_sha256": "a" * 64,
        "frame_w": FRAME_W,
        "frame_h": FRAME_H,
        "fps": 30.0,
        "frame_count": 300,
        "duration_s": 10.0,
        "proposed_hoop": {"x1": 200.0, "y1": 40.0, "x2": 240.0, "y2": 70.0},
        "starting_box": {"x1": 200.0, "y1": 40.0, "x2": 240.0, "y2": 70.0},
        "proposal_reason": "Automatic hoop estimate (fake).",
    }


FAKE_CALLS: list = []


def fake_run_analysis(video_path, out_dir, *, hoop, proposed_hoop, preview_frame_w, preview_frame_h,
                      max_frames=None, yolo_model_path=None, progress_cb=None):
    FAKE_CALLS.append({"hoop": hoop, "max_frames": max_frames})
    if progress_cb:
        progress_cb(0.5)
        progress_cb(1.0)
    d = Path(out_dir) / "session_fake"
    d.mkdir(parents=True, exist_ok=True)
    confirmed = hoop is not None
    outcomes = ["made", "missed", "uncertain", "made"] if confirmed else ["uncertain"] * 4
    reasons = (
        ["made: clean entry", "missed: rim out", "uncertain: insufficient valid ball track near hoop",
         "made: clean entry"]
        if confirmed
        else ["uncertain: hoop not confirmed"] * 4
    )
    pd.DataFrame(
        {
            "shot_id": [1, 2, 3, 4],
            "start_frame": [10, 70, 130, 190],
            "peak_frame": [30, 90, 150, 210],
            "end_frame": [50, 110, 170, 230],
        }
    ).to_csv(d / "shot_attempts.csv", index=False)
    pd.DataFrame(
        {
            "shot_id": [1, 2, 3, 4],
            "release_frame": [30, 90, 150, 210],
            "outcome": outcomes,
            "outcome_confidence": [0.8, 0.7, float("nan"), 0.75],
            "make_miss_reason": reasons,
        }
    ).to_csv(d / "shot_outcomes.csv", index=False)
    pd.DataFrame(
        {
            "shot_id": [1, 2, 3, 4],
            "release_elbow_angle_deg": [150.0, float("nan"), 160.0, 155.0],
            "knee_flexion_min_deg": [40.0, 35.0, float("nan"), 38.0],
            "wrist_height_relative_to_shoulder_torso": [0.3, 0.2, 0.25, float("nan")],
            "follow_through_status": ["observed_end", "", "observed_end", "observed_end"],
            "feedback_tags": ["body_drift_right", "", "", "a,b"],
        }
    ).to_csv(d / "shot_form_metrics.csv", index=False)
    (d / "metrics.json").write_text(
        json.dumps(
            {
                "hoop_calibration_status": "manual_confirmed" if confirmed else "auto_rejected",
                "pose_detection_rate": 0.97,
                "frames_processed": 300,
            }
        )
    )
    _tiny_mp4(d / "annotated_video.mp4")
    for sid in (1, 2, 3, 4):
        _tiny_mp4(d / "shots" / f"shot_{sid:03d}.mp4")
    thumbs = {}
    for sid in (1, 2, 3, 4):
        p = d / "thumbs" / f"shot_{sid:03d}.jpg"
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), np.zeros((60, 80, 3), dtype=np.uint8))
        thumbs[sid] = p
    return {
        "artifact_dir": d,
        "thumbs": thumbs,
        "fps": 30.0,
        "frame_count": 300,
        "frames_done": 300 if max_frames is None else min(300, max_frames),
        "frame_w": FRAME_W,
        "frame_h": FRAME_H,
        "hoop_calibration_status": "manual_confirmed" if confirmed else "auto_rejected",
        "outcomes_enabled": confirmed,
    }


@pytest.fixture
def fake_pipeline(monkeypatch):
    FAKE_CALLS.clear()
    monkeypatch.setattr(pipeline_adapter, "run_preview", fake_run_preview)
    monkeypatch.setattr(pipeline_adapter, "run_analysis", fake_run_analysis)
    return FAKE_CALLS


_TINY_MP4: Optional[bytes] = None


def tiny_mp4_bytes() -> bytes:
    """A real (decodable) 1 s 320x240 MP4, so uploads pass the server's probe."""
    global _TINY_MP4
    if _TINY_MP4 is None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            _TINY_MP4 = _tiny_mp4(Path(tmp) / "tiny.mp4", frames=30).read_bytes()
    return _TINY_MP4


def upload(client, headers, data: Optional[bytes] = None, **fields):
    files = {"file": ("clip.mp4", tiny_mp4_bytes() if data is None else data, "video/mp4")}
    return client.post("/api/v1/sessions", headers=headers, files=files, data=fields)


def run_jobs(client) -> int:
    return client.app.state.worker.run_pending()


DEFAULT_HOOP = {"x1": 200, "y1": 40, "x2": 240, "y2": 70}


def analyzed_session(client, headers, hoop: Optional[dict] = DEFAULT_HOOP, **fields) -> dict:
    r = upload(client, headers, **fields)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    run_jobs(client)
    r = client.post(f"/api/v1/sessions/{sid}/analyze", headers=headers, json={"hoop": hoop})
    assert r.status_code == 202, r.text
    run_jobs(client)
    r = client.get(f"/api/v1/sessions/{sid}", headers=headers)
    assert r.status_code == 200
    return r.json()
