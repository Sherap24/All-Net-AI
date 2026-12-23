"""Thumbnails, the empty court and the still frame.
Usage: stills.py WORK OUT court | thumbs | frame"""
import json, os, sys
import cv2, numpy as np
import grade, layout as L


def save(path, im, q=75):
    cv2.imwrite(path, im[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, q, cv2.IMWRITE_JPEG_PROGRESSIVE, 1, cv2.IMWRITE_JPEG_OPTIMIZE, 1])


def court(work, out):
    import bpy, scene, physics as X
    net = X.Net()
    for _ in range(900):
        net.step(1 / 1200, None, None, None)
    S = scene.build(work, hoop_light=float(os.environ.get("HOOP", .16)))
    # same court, phone a step back and tipped up: the numeral gets the sky, the pool stays low in frame
    L.CAM, L.AIM, L.FOCAL = np.array([-4.6, -9.6, 1.25]), np.array([-2.05, 0.0, 3.05]), 0.86
    scene.camera(); scene.actors(work, None, None, None, net.x[None]); scene.blur(False)
    k = float(os.environ.get("SCALE", 1))
    S.render.resolution_x, S.render.resolution_y = int(1080 * k), int(1920 * k)
    S.cycles.samples = int(os.environ.get("SPP", 400))
    S.render.filepath = f"{work}/court.exr"; bpy.ops.render.render(write_still=True)
    x = grade.read(f"{work}/court.exr")
    save(f"{out}/court-night.jpg", grade.Grade(x.shape[1], x.shape[0], seed=5, shaft=False)(x, grain=.012), 86)


def thumbs(work, out):
    import compose
    wk = compose.Work(work); G = grade.Grade(seed=9)
    for s in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../src/sample/shots.json")))["shots"]:
        sid = s["id"]
        z = np.load(f"{work}/plan/plan-{sid:02d}.npz"); meta = json.loads(str(z["meta"]))
        m, p = wk.layers(sid)
        ball, tr = z["ball"], meta["prm"]["tr"]
        d = np.linalg.norm(ball - [0, 0, 3.05], axis=1)
        inside = np.flatnonzero((np.arange(len(ball)) / 30 > tr + .3) & (d < .62))
        arrive = int(inside[0]) if len(inside) else 45
        rel = int(np.ceil(tr * 30))
        # always a frame before the result is decided, near the rim or at the release
        near = sid % 5 not in (1, 4)
        f = arrive - [0, 1, 0, 2, 0][sid % 5] if near else rel + (sid % 3)
        im = G(wk.frame(f, m, p))
        w, h = 450, 800   # a tighter 9:16 crop, so ball and rim (or ball and hands) read at list size
        x0, y0 = (L.W - w if near else 0), (40 if near else [120, 150, 60][s["spot"]])
        save(f"{out}/thumb-{sid:02d}.jpg", cv2.resize(im[y0:y0 + h, x0:x0 + w], (270, 480), interpolation=cv2.INTER_AREA), 78)
        print(sid, "frame", f, "arrive", arrive, flush=True)


def frame(work, out, sid=25, f=None):
    import compose
    wk = compose.Work(work); m, p = wk.layers(sid)
    tr = json.loads(str(np.load(f"{work}/plan/plan-{sid:02d}.npz")["meta"]))["prm"]["tr"]
    f = int(tr * 30) + 4 if f is None else f
    save(f"{out}/film-frame.jpg", grade.Grade(seed=3)(wk.frame(f, m, p)), 86)


if __name__ == "__main__":
    dict(court=court, thumbs=thumbs, frame=frame)[sys.argv[3]](sys.argv[1], sys.argv[2])
