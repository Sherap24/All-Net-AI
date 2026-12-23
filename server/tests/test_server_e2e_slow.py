"""Real end-to-end run of the pipeline through the API (slow: MediaPipe on CPU).

    python -m pytest -m slow server/tests/test_server_e2e_slow.py -q
"""

from __future__ import annotations

import subprocess
import tempfile
import time

import pytest

from server.app.media import find_ffmpeg
from server.tests.conftest import ROOT, auth

DEMO = ROOT / "assets" / "demo_annotated_clip.mp4"


def _wait(c, h, sid, statuses, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = c.get(f"/api/v1/sessions/{sid}", headers=h).json()
        if s["status"] in statuses:
            return s
        time.sleep(0.5)
    raise AssertionError(f"timed out waiting for {statuses}: {s}")


@pytest.mark.slow
@pytest.mark.skipif(not DEMO.exists(), reason="demo clip missing")
def test_demo_clip_end_to_end(make_client, tmp_path, monkeypatch):
    system_tmp = tmp_path / "system-tmp"
    system_tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(system_tmp))
    c = make_client(worker_inline=True, worker_poll_s=0.2, max_frames=150, beta_all_pro=True,
                    max_upload_mb=50)
    h = auth(c)
    t0 = time.time()
    with open(DEMO, "rb") as f:
        r = c.post("/api/v1/sessions", headers=h, files={"file": ("demo.mp4", f, "video/mp4")},
                   data={"title": "Demo", "camera_position": "side"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    s = _wait(c, h, sid, ("preview_ready", "failed"), 120)
    assert s["status"] == "preview_ready", s["error"]
    pv = c.get(f"/api/v1/sessions/{sid}/preview", headers=h).json()
    assert pv["frame_w"] == 848 and pv["frame_h"] == 478
    hoop = pv["proposed_hoop"] or pv["starting_box"]
    t1 = time.time()
    r = c.post(f"/api/v1/sessions/{sid}/analyze", headers=h, json={"hoop": hoop})
    assert r.status_code == 202, r.text
    s = _wait(c, h, sid, ("done", "failed"), 600)
    t2 = time.time()
    assert s["status"] == "done", s["error"]
    print(f"\npreview {t1 - t0:.1f}s, analysis {t2 - t1:.1f}s, total {t2 - t0:.1f}s")
    # No copy of the footage may outlive the job, wherever the pipeline puts its own.
    assert [p for p in system_tmp.rglob("*") if p.suffix == ".mp4"] == []
    assert list((c.app.state.storage.root / "tmp").rglob("*.mp4")) == []
    assert s["hoop_confirmed"] is True
    assert s["analysis"]["hoop_calibration_status"] in ("manual_confirmed", "auto_confirmed")
    assert s["analysis"]["truncated"] is True and s["analysis"]["frames_analyzed"] == 150
    assert isinstance(s["shots"], list) and len(s["shots"]) >= 1
    shot = s["shots"][0]
    assert shot["outcome"] in ("made", "missed", "uncertain")
    assert shot["thumbnail_url"] and shot["clip_url"] and s["annotated_video_url"]
    assert c.get(shot["thumbnail_url"].split("testserver")[1]).status_code == 200
    clip = c.get(shot["clip_url"].split("testserver")[1])
    assert clip.status_code == 200 and len(clip.content) > 1000
    if find_ffmpeg():
        assert s["analysis"]["videos_h264"] is True
        storage_clip = c.app.state.storage.root / "sessions" / sid / "media" / "clips" / "shot_001.mp4"
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=codec_name", "-of", "csv=p=0", str(storage_clip)],
            capture_output=True, text=True,
        )
        if out.returncode == 0:
            assert out.stdout.strip() == "h264"
    assert s["stats"]["attempts"] == len([x for x in s["shots"] if x["final_outcome"] != "not_a_shot"])
