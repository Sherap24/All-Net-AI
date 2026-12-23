"""Composite, grade and encode. Usage: compose.py WORK OUT id [id...]"""
import json, os, subprocess, sys
import cv2, numpy as np
import grade, layout as L, plan

W, H, N, FADE = L.W, L.H, 78, 5
CRF = os.environ.get("CRF", "20.5")


def paste(cur, plate, r, b):
    """Blend a cropped render over the frame only where it differs from the empty plate."""
    x0, y0, x1, y1 = b
    r = r[:y1 - y0, :x1 - x0]
    y1, x1 = y0 + r.shape[0], x0 + r.shape[1]
    p, c = plate[y0:y1, x0:x1], cur[y0:y1, x0:x1]
    d = np.abs(np.sqrt(np.maximum(r, 0)) - np.sqrt(np.maximum(p, 0))).max(2)
    d = cv2.GaussianBlur(d, (0, 0), 1.0)
    m = np.clip((d - .010) / .014, 0, 1).astype(np.float32)
    m = cv2.GaussianBlur(cv2.dilate(m, np.ones((5, 5), np.uint8)), (0, 0), 1.4)
    e = np.minimum(np.minimum(np.arange(r.shape[1])[None] + 1, r.shape[1] - np.arange(r.shape[1])[None]) if x0 > 0 or x1 < W else 99,
                   np.minimum(np.arange(r.shape[0])[:, None] + 1, r.shape[0] - np.arange(r.shape[0])[:, None]))
    ex = np.arange(r.shape[1], dtype=np.float32)[None]
    e = np.minimum(np.where(x0 > 0, ex, 99), np.where(x1 < W, r.shape[1] - 1 - ex, 99))
    ey = np.arange(r.shape[0], dtype=np.float32)[:, None]
    e = np.minimum(e, np.minimum(np.where(y0 > 0, ey, 99), np.where(y1 < H, r.shape[0] - 1 - ey, 99)))
    m = (m * np.clip(e / 4, 0, 1))[..., None]
    c += (r - c) * m


class Work:
    def __init__(self, work):
        self.w = work
        self.A, self.B = (grade.read(f"{work}/plate{k}.exr") for k in "AB")

    def layers(self, sid):
        m = json.load(open(f"{self.w}/L_shot{sid:02d}/man.json"))
        p = json.load(open(f"{self.w}/L_perf{m['perf'][0]}{m['perf'][1]}/man.json"))
        return m, p

    def frame(self, f, m, p):
        plate = self.B if m["dim"] else self.A
        cur = plate.copy()
        for fn, b in p[f + m["off"]]:
            r = grade.read(fn)
            paste(cur, self.A, r, b) if not m["dim"] else paste(cur, plate, r, b)
        for fn, b in m["frames"].get(str(f), []):
            paste(cur, plate, grade.read(fn), b)
        return cur


def clip(wk, out, sid, keep=None):
    m, p = wk.layers(sid)
    G = grade.Grade(seed=sid)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
                           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-profile:v", "main", "-level", "3.1",
                           "-preset", "veryslow", "-crf", CRF, "-x264-params", "aq-mode=3:aq-strength=0.9:keyint=78:scenecut=0", "-colorspace", "bt709", "-color_primaries", "bt709",
                           "-color_trc", "bt709", "-color_range", "tv", "-movflags", "+faststart", "-an", f"{out}/shot-{sid:02d}.mp4"], stdin=subprocess.PIPE)
    first = None
    for f in range(N):
        x = wk.frame(f, m, p)
        if f == 0:
            first = x.copy()
        k = (f - (N - 1 - FADE)) / (FADE + 1)
        if k > 0:   # short dissolve back to the first frame, so the clip loops without a jump
            k = k * k * (3 - 2 * k)
            x = x * (1 - k) + first * k
        im = G(x)
        ff.stdin.write(im.tobytes())
        if keep is not None:
            keep[f] = im
    ff.stdin.close(); ff.wait()


if __name__ == "__main__":
    work, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    wk = Work(work)
    for a in sys.argv[3:]:
        k = {}
        clip(wk, out, int(a), k)
        np.savez(f"{work}/graded-{int(a):02d}.npz", **{str(i): v[::1] for i, v in k.items()}) if os.environ.get("KEEP") else None
        print(a, os.path.getsize(f"{out}/shot-{int(a):02d}.mp4") // 1024, "KB", flush=True)
