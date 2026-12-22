"""Verify the clips from the encoded files. Usage: check.py WORK OUT. Writes contact sheets to WORK."""
import glob, json, os, subprocess, sys
import cv2, numpy as np
import layout as L

work, out = sys.argv[1:3]
shots = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../src/sample/shots.json")))["shots"]
total, bad, rows = 0, 0, []
for s in shots:
    f = f"{out}/shot-{s['id']:02d}.mp4"
    p = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-count_frames", "-of", "json", f]))
    v = p["streams"][0]
    head = open(f, "rb").read(4096)
    ok = (len(p["streams"]) == 1 and v["codec_name"] == "h264" and v["profile"] in ("Main", "Constrained Baseline") and v["pix_fmt"] == "yuv420p"
          and (v["width"], v["height"]) == (720, 1280) and v["r_frame_rate"] == "30/1" and v["nb_read_frames"] == "78" and b"moov" in head)
    total += os.path.getsize(f); bad += not ok
    print(f"{s['id']:02d} {s['outcome']:9} film={s['film']:6} {v['profile']} {v['width']}x{v['height']} {v['r_frame_rate']} "
          f"{v['nb_read_frames']}f {float(p['format']['duration']):.2f}s {os.path.getsize(f)//1024}KB {'ok' if ok else 'BAD'}")
    z = np.load(f"{work}/plan/plan-{s['id']:02d}.npz"); b = z["ball"]; t = np.arange(len(b))
    meta = json.loads(str(z["meta"]))
    near = np.flatnonzero((np.linalg.norm(b - [0, 0, 3.05], axis=1) < .6) & (t > 28))
    a = int(near[0]) if len(near) else 44
    c = cv2.VideoCapture(f); fr = []
    while True:
        g, im = c.read()
        if not g:
            break
        fr.append(im)
    cells = [cv2.resize(fr[min(a + k, 72)][190:520, 480:720], (180, 247), interpolation=cv2.INTER_AREA) for k in (0, 3, 6, 9, 12, 15, 18, 21, 25, 29)]
    row = np.hstack(cells)
    cv2.putText(row, f"{s['id']} {s['outcome']} film:{s['film']} {meta['kind']}", (4, 14), 0, .45, (0, 255, 255), 1)
    rows.append(row)
for i in range(0, 32, 8):
    cv2.imwrite(f"{work}/contact-{i // 8 + 1}.png", np.vstack(rows[i:i + 8]))
print(f"total {total / 1e6:.2f} MB, {bad} bad")
sys.exit(bad > 0)
