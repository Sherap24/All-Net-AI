"""Checks the clips the app saved: the whole shot, once at a quarter of the speed and once at normal speed. Usage: check-clips.py <folder>"""
import json
import pathlib
import subprocess
import sys

lengths = []
for clip in sorted(pathlib.Path(sys.argv[1]).glob("*.mp4")):
    # Decodes every picture, so a damaged clip fails.
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=codec_type,width,height,duration,nb_read_frames", "-of", "json", clip],
        check=True, capture_output=True, text=True,
    )
    if out.stderr.strip():
        sys.exit(f"{clip.name}: {out.stderr}")
    streams = json.loads(out.stdout)["streams"]
    print(clip.name, streams)
    assert [s["codec_type"] for s in streams] == ["video"], "video only, no sound"
    lengths.append((float(streams[0]["duration"]), int(streams[0]["nb_read_frames"])))

assert len(lengths) == 2, f"{len(lengths)} clips, not 2"
(short, a), (long, b) = sorted(lengths)
assert a == b and a > 30, f"both have every picture: {a} and {b}"
assert 3.8 < long / short < 4.2, f"the slow one is {long / short:.2f} times as long"
