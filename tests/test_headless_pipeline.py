"""The analysis pipeline must be importable and runnable without Streamlit."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_pipeline_module_imports_without_streamlit():
    code = (
        "import sys\n"
        "import src.pipeline.run as run\n"
        "assert 'streamlit' not in sys.modules, 'streamlit was imported'\n"
        "for name in ('process_video', 'save_session_results', 'run_video_file',\n"
        "             'resolve_manual_hoop_box', 'resolve_manual_rim_zone'):\n"
        "    assert callable(getattr(run, name)), name\n"
        "print('ok')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip().endswith("ok")


def test_progress_callback_is_optional_in_signature():
    import inspect

    from src.pipeline.run import process_video

    assert inspect.signature(process_video).parameters["progress_callback"].default is None


def test_run_pipeline_script_parses_boxes():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import argparse

        import run_pipeline
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    assert run_pipeline.parse_box("1,2,30,40") == {"x1": 1.0, "y1": 2.0, "x2": 30.0, "y2": 40.0}
    assert run_pipeline.parse_box(None) is None
    for bad in ("1,2,3", "a,b,c,d", "10,10,5,20"):
        with pytest.raises(argparse.ArgumentTypeError):
            run_pipeline.parse_box(bad)


def test_run_pipeline_script_rejects_missing_video(tmp_path):
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_pipeline.py"), str(tmp_path / "nope.mp4")],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert proc.returncode == 2 and "video not found" in proc.stderr


def test_app_py_has_no_pipeline_bodies_left():
    text = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "def process_video" not in text and "def save_session_results" not in text
    assert "from src.pipeline.run import" in text
