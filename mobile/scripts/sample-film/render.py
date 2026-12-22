"""Render the layers. Usage: render.py WORK sim|plate|perf|shot [args]  (run by make.sh)."""
import json, os, pickle, sys, time
import numpy as np
import bpy
import body, layout as L, plan, physics as X, scene, wardrobe

W, H = L.W, L.H
LAMPS = [np.array([-2.0, 2.4, 7.6]), np.array([-3.2, -3.4, 7.8])]
SPP = int(os.environ.get("SPP", 36))


def nominal(spot, k):
    s = dict(spot=spot, prm=plan.perf_params(spot, k))
    p0, B = plan.release(s)
    d = np.linalg.norm(p0[:2]); th = np.radians(51.5); dz = X.RIM_Z - p0[2]
    v = np.sqrt(9.81 * d * d / (2 * np.cos(th) ** 2 * (d * np.tan(th) - dz)))
    h = -p0[:2] / d
    return B.T @ np.array([*(h * v * np.cos(th)), v * np.sin(th)])


def sim(work, spot, k):
    b = body.Body(); wd = wardrobe.Wardrobe(b)
    V, path, _ = body.solve(b, nominal(spot, k), plan.perf_params(spot, k))
    parts = wd.simulate(V, f"{work}/sim{spot}{k}")
    o, B = L.spot_frame(spot)
    parts = {n: ((o + f @ B.T).astype(np.float32), F) for n, (f, F) in parts.items()}
    pickle.dump((parts, o + path @ B.T), open(f"{work}/perf{spot}{k}.pkl", "wb"))


def px_box(P, pad):
    q = L.project(P)
    x0, x1 = q[:, 0].min() * W - pad, q[:, 0].max() * W + pad
    y0, y1 = q[:, 1].min() * H - pad, q[:, 1].max() * H + pad
    b = [int(max(0, x0)), int(max(0, y0)), int(min(W, x1 + 1)), int(min(H, y1 + 1))]
    return b if b[2] - b[0] > 3 and b[3] - b[1] > 3 else None


def shadows(P):
    """Where points fall as shadows on the floor and on the backboard."""
    out = []
    for lamp in LAMPS:
        d = P - lamp
        out.append(lamp + d * (lamp[2] / np.maximum(-d[:, 2:3], 1e-3)))
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (X.BOARD_X - lamp[0]) / d[:, 0:1]
        q = lamp + d * t
        ok = (t[:, 0] > 1) & (np.abs(q[:, 1]) < 1.05) & (q[:, 2] > 2.75) & (q[:, 2] < 4.1)
        if ok.any():
            out.append(q[ok])
    return out


def merge(bs):
    bs = [b for b in bs if b]
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    go = True
    while go:
        go = False
        for i in range(len(bs)):
            for j in range(i + 1, len(bs)):
                a, b = bs[i], bs[j]
                m = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                if area(m) < area(a) + area(b) + 9000:
                    bs = [x for n, x in enumerate(bs) if n not in (i, j)] + [m]; go = True; break
            if go:
                break
    return bs


def shoot(S, frame, boxes, stem):
    R = S.render
    S.frame_set(frame)
    out = []
    for i, b in enumerate(boxes):
        if b is None:
            R.use_border = False
        else:
            R.use_border = R.use_crop_to_border = True
            R.border_min_x, R.border_max_x = (b[0] + .001) / W, (b[2] + .001) / W
            R.border_min_y, R.border_max_y = 1 - (b[3] - .001) / H, 1 - (b[1] - .001) / H
        R.filepath = f"{stem}_{i}.exr"
        bpy.ops.render.render(write_still=True)
        out.append((R.filepath, b))
    return out


def ball_points(c, r=X.R * 1.05):
    t = np.arange(12) / 12 * 2 * np.pi
    ring = np.stack([np.cos(t), np.sin(t), 0 * t], 1)
    return np.concatenate([c + r * ring, c + r * ring[:, [0, 2, 1]], c + r * ring[:, [2, 0, 1]]])


def plate(work):
    net = X.Net()
    for _ in range(900):
        net.step(1 / 1200, None, None, None)
    S = scene.build(work); scene.camera(); scene.actors(work, None, None, None, net.x[None])
    scene.blur(False); S.cycles.samples = 400
    for nm, k in (("A", 1.0), ("B", 0.38)):
        scene.set_hoop_light(k)
        S.render.filepath = f"{work}/plate{nm}.exr"; bpy.ops.render.render(write_still=True)


def moving_ball(c, i):
    a, b, d = c[max(i - 1, 0)], c[i], c[min(i + 1, len(c) - 1)]
    return np.concatenate([ball_points(b), ball_points(b + (a - b) * .22), ball_points(b + (d - b) * .22)])


def perf(work, spot, k, only=None):
    d = f"{work}/L_perf{spot}{k}"; os.makedirs(d, exist_ok=True)
    parts, path = pickle.load(open(f"{work}/perf{spot}{k}.pkl", "rb"))
    tr = plan.perf_params(spot, k)["tr"]
    n = len(path)
    ball = path                                # hidden after release: it leaves with the shot layer
    S = scene.build(work); scene.camera()
    scene.actors(d, parts, ball, np.tile([0, 0, 0, 1.0], (n, 1)), None); scene.blur(); S.cycles.samples = SPP
    man = json.load(open(f"{d}/man.json")) if only else []
    for f in only or range(n):
        bpy.data.objects["ball"].hide_render = f / 30 > tr
        P = np.concatenate([p[f][::7] for p, _ in parts.values()])
        bx = [px_box(P, 9), px_box(shadows(P)[0], 9)]
        if f / 30 <= tr:
            B = moving_ball(ball, f)
            bx += [px_box(B, 7), px_box(shadows(B)[0], 7)]
        m = shoot(S, f, merge(bx), f"{d}/{f:03d}")
        if only:
            man[f] = m
        else:
            man.append(m)
    json.dump(man, open(f"{d}/man.json", "w"))


def shot(work, sid, only=None):
    z = np.load(f"{work}/plan/plan-{sid:02d}.npz"); s = json.loads(str(z["meta"]))
    d = f"{work}/L_shot{sid:02d}"; os.makedirs(d, exist_ok=True)
    parts, path = pickle.load(open(f"{work}/perf{s['perf'][0]}{s['perf'][1]}.pkl", "rb"))
    off, tr = s["off"], s["prm"]["tr"]
    ball, n = z["ball"].copy(), len(z["ball"])
    n = 78
    ball = ball[:n + 1]; net = z["net"][:n + 1]
    pre = np.arange(len(ball)) / 30 < tr
    ball[pre] = path[off:off + len(ball)][pre]
    parts = {k: (f[off:off + n + 1], F) for k, (f, F) in parts.items()}
    S = scene.build(work); scene.camera()
    scene.actors(d, parts, ball, z["spin"][:n + 1], net); scene.blur(); S.cycles.samples = SPP
    dim = s["outcome"] == "uncertain"
    scene.set_hoop_light(.38 if dim else 1.0)
    rest = net[0]
    man = {}
    hoop = np.concatenate([[[x, y, zz] for x in (-.26, .30) for y in (-.26, .26) for zz in (2.58, 3.08)]])
    for f in range(n):
        if only and f not in only:
            continue
        if pre[f] and not only:
            continue
        B = moving_ball(ball, f)
        bx = [px_box(B, 6)]
        sh = shadows(B)
        bx += [px_box(q, 6) for q in sh if np.abs(q).max() < 12]
        if np.abs(net[f] - rest).max() > .002 or np.linalg.norm(ball[f] - [0, 0, 3.0]) < .55:
            bx.append(px_box(np.concatenate([hoop, net[f]]), 6))
        man[f] = shoot(S, f, merge(bx) if not only else [None], f"{d}/{f:03d}")
    json.dump(dict(dim=dim, off=off, perf=s["perf"], frames=man), open(f"{d}/man.json", "w"))


if __name__ == "__main__":
    work, cmd, a = sys.argv[1], sys.argv[2], sys.argv[3:]
    t = time.time()
    if len(a) == 0:
        dict(plate=plate)[cmd](work)
    for x in a:
        if cmd in ("sim", "perf"):
            if x.endswith("+"):   # redo only the frames with the ball in hand
                n = int(plan.perf_params(int(x[0]), int(x[1]))["tr"] * 30) + 1
                perf(work, int(x[0]), int(x[1]), list(range(n)))
            else:
                {"sim": sim, "perf": perf}[cmd](work, int(x[0]), int(x[1]))
        else:
            shot(work, int(x))
        print("DONE", cmd, x, round(time.time() - t, 1), flush=True)
