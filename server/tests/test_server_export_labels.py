from __future__ import annotations

import json

import pandas as pd

from server.export_labels import export_labels
from server.tests.conftest import analyzed_session, auth
from src.eval.labels import LABEL_COLUMNS


def test_export_only_consenting_users(client, fake_pipeline, tmp_path):
    h_yes = auth(client, email="yes@example.com", consent_training=True)
    h_no = auth(client, email="no@example.com", consent_training=False)
    s_yes = analyzed_session(client, h_yes, camera_position="behind", orientation="landscape")
    s_no = analyzed_session(client, h_no)
    for sid, h in ((s_yes["id"], h_yes), (s_no["id"], h_no)):
        client.put(f"/api/v1/sessions/{sid}/shots/1/correction", headers=h, json={"label": "made"})
        client.put(f"/api/v1/sessions/{sid}/shots/2/correction", headers=h, json={"label": "not_a_shot"})
        client.put(f"/api/v1/sessions/{sid}/shots/3/correction", headers=h, json={"label": "cant_tell"})
        client.post(f"/api/v1/sessions/{sid}/missed-shot", headers=h, json={"time_s": 5.0, "label": "missed"})

    out = tmp_path / "labels"
    written = export_labels(client.app.state.session_factory, out)
    assert written == {s_yes["id"]: 4}
    assert not (out / s_no["id"]).exists()

    df = pd.read_csv(out / s_yes["id"] / "attempts.csv", keep_default_na=False, dtype=str)
    assert list(df.columns) == LABEL_COLUMNS
    assert df["outcome_label"].tolist() == ["make", "", "not_determinable", "miss"]
    assert df["is_attempt"].tolist() == ["1", "0", "1", "1"]
    assert df["release_frame"].tolist() == ["30", "90", "150", "150"]
    assert df["label_source"].tolist()[:3] == ["app_user_correction"] * 3
    assert df["label_source"].tolist()[3] == "app_user_missed"
    assert set(df["camera_position"]) == {"behind_shooter"}
    assert set(df["orientation"]) == {"landscape"}
    assert df["rim_cross_frame"].tolist() == [""] * 4  # unknown, never 0
    assert all(v.startswith("app_user:") for v in df["labeler"])
    assert "example.com" not in (out / s_yes["id"] / "attempts.csv").read_text()
    meta = json.loads((out / s_yes["id"] / "meta.json").read_text())
    assert meta["session_id"] == s_yes["id"] and meta["source"] == "all_net_ai_app"
