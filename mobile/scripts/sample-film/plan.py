"""Choose a physically simulated launch for every shot in src/sample/shots.json."""
import json, os, sys
import numpy as np
import layout as L, physics as X

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = json.load(open(os.path.join(HERE, "../../src/sample/shots.json")))["shots"]
KIND = {
    "made": ["swish", "swish_high", "bank", "rim_in", "swish_flat", "back_in"],
    "missed": ["front", "back", "short", "rattle_out", "side", "long_board"],
    "u_made": ["rattle_in", "soft_in"],
    "u_missed": ["rattle_out_u", "in_out"],
}
DUR = 2.6


def perf_params(spot, k):
    """Three takes of the shooting motion per spot; shots reuse them with different start offsets and launches."""
    r = np.random.default_rng(40 + spot * 10 + k)
    u = lambda a, b: round(float(r.uniform(a, b)), 3)
    return dict(tr=u(.68, .74), jump=[.10, .16, .13][k] + u(-.01, .01), dip=[.17, .22, .19][k], relz=[2.27, 2.33, 2.30][k],
                relx=u(.33, .38), setz=u(1.88, 1.95), dipball=u(.90, 1.0), hold=[1.15, .85, 1.0][k], yaw=u(9, 18), dur=2.6 + 5 / 30)


def performances():
    c = {}
    out = []
    for s in SHOTS:
        key = ("u_" if s["outcome"] == "uncertain" else "") + s["film"]
        k = c.get(key, 0); c[key] = k + 1
        n = c.get(s["spot"], 0); c[s["spot"]] = n + 1
        pf = perf_params(s["spot"], n % 3)
        off = [0, 2, 1, 3, 4][s["id"] % 5]
        prm = dict(pf, tr=pf["tr"] - off / 30)
        out.append(dict(s, perf=[s["spot"], n % 3], off=off, kind=KIND[key][k % len(KIND[key])], prm=prm, seed=100 + s["id"]))
    return out


def release(s):
    o, B = L.spot_frame(s["spot"])
    q = s["prm"]
    return o + B @ np.array([q["relx"], -0.15, q["relz"] + q["jump"] * 0.86]), B


def net_gap(P):
    """Smallest on-screen distance between ball and net while the ball is lower than the rim (frame widths)."""
    q = L.project(P)
    n = L.project(np.array([[0, 0, 2.85]]))[0]
    dx = np.abs(q[:, 0] - n[0]); dy = np.abs(q[:, 1] - n[1]) * L.H / L.W
    return np.maximum(dx, dy)


def choose(s, N=6000):
    r = np.random.default_rng(s["seed"])
    p0, B = release(s)
    d = np.linalg.norm(p0[:2])
    aim = -p0[:2] / d
    k = s["kind"]
    lo, hi = {"swish_high": (54, 58), "swish_flat": (47, 49.5), "bank": (49, 54)}.get(k, (49, 55))
    th = np.radians(r.uniform(lo, hi, N))
    # solve range for a chosen miss distance along the shot line, plus lateral error
    along = {"swish": (-.05, .08), "swish_high": (-.05, .08), "swish_flat": (-.02, .08), "bank": (.35, 1.1), "front": (-.36, -.18),
             "short": (-.85, -.55), "back": (.16, .42), "long_board": (.4, .95)}.get(k, (-.32, .36))
    lat = {"short": .10, "swish": .02, "bank": .35, "side": .34, "front": .12, "back": .14}.get(k, .22)
    x = d + r.uniform(*along, N); y = r.uniform(-lat, lat, N)
    dz = X.RIM_Z - p0[2]
    v = np.sqrt(9.81 * x ** 2 / (2 * np.cos(th) ** 2 * (x * np.tan(th) - dz))) * 1.013
    ang = np.arctan2(y, x)
    ca, sa = np.cos(ang), np.sin(ang)
    hx, hy = aim[0] * ca - aim[1] * sa, aim[0] * sa + aim[1] * ca
    v0 = np.stack([v * np.cos(th) * hx, v * np.cos(th) * hy, v * np.sin(th)], 1)
    spin = r.uniform(11, 17, N)
    w0 = np.stack([hy, -hx, 0 * hx], 1) * spin[:, None]
    T = DUR - s["prm"]["tr"]
    e = X.search(np.repeat(p0[None], N, 0), v0, w0, T)
    P = e["tr"]
    dur = e["last"] - e["first"]
    m, h = e["made"], e["hits"]
    end = np.minimum(np.where(np.isnan(e["last"]), 9, e["last"]), 9)
    settle = s["prm"]["tr"] + np.nan_to_num(e["last"], nan=0)
    along_first = -(e["firstx"])  # >0 means front side (toward the shooter)
    late = settle < np.where(m, 1.98, 2.08)
    ok = {
        "swish": m & (h == 0) & ~e["board"],
        "swish_high": m & (h == 0) & ~e["board"],
        "swish_flat": m & (h == 0) & ~e["board"],
        "bank": m & e["boardfirst"] & (h <= 1),
        "rim_in": m & (h >= 1) & (h <= 2) & ~e["board"],
        "back_in": m & (h >= 1) & (h <= 3) & (e["firstx"] > .1),
        "rattle_in": m & (h >= 3) & (dur > .22),
        "soft_in": m & (h >= 2) & (dur > .3),
        "front": ~m & (h >= 1) & (h <= 2) & (along_first > .1),
        "back": ~m & (h >= 1) & (h <= 2) & (e["firstx"] > .12) & ~e["board"],
        "side": ~m & (h >= 1) & (h <= 2) & (np.abs(e["firstx"]) < .17),
        "short": ~m & (h == 0) & ~e["board"],
        "rattle_out": ~m & (h >= 3) & (dur > .2),
        "long_board": ~m & e["board"] & (h >= 1),
        "rattle_out_u": ~m & (h >= 3) & (dur > .22),
        "in_out": ~m & (h >= 3) & (dur > .3),
    }[k] & late
    idx = np.flatnonzero(ok)
    if s["film"] == "missed" and len(idx):
        # below the rim a miss must stay clear of the net on screen (less strict for the hard clips)
        need = 0.055 if s["outcome"] == "missed" else 0.045
        keep = []
        for i in idx[:400]:
            tr = P[:, i]
            low = (tr[:, 2] < 3.0) & (tr[:, 2] > 2.5) & (np.arange(len(tr)) / 30 > 0.45)
            inframe = L.project(tr[low])[:, 0] if low.any() else np.array([9])
            if low.any() and net_gap(tr[low]).min() > need and inframe.max() < .99 and inframe.min() > .35:
                keep.append(i)
        idx = np.array(keep, int)
    else:
        idx = idx[:400]
    print(s["id"], k, "candidates", len(idx), flush=True)
    r.shuffle(idx)
    for i in idx[:40]:
        A, Q, net = X.play(p0, v0[i], w0[i], s["prm"]["tr"], DUR)
        inside = np.hypot(A[:, 0], A[:, 1]) < .22
        thru = (inside & (A[:, 2] < 2.95) & (A[:, 2] > 2.68)).sum() >= 1 and (A[-1, 2] < 2.6)
        thru &= not np.any((A[:, 2] < 2.6) & (np.arange(len(A)) < np.argmax(inside & (A[:, 2] < 2.95))) & (np.arange(len(A)) > 40))
        # the result has to be plain before the loop dissolve starts (frame 72)
        thru &= A[65, 2] < 2.62
        entered = (inside & (A[:, 2] < 2.93) & (A[:, 2] > 2.6)).any()
        if (s["film"] == "made" and thru) or (s["film"] == "missed" and not entered and A[-1, 2] < 2.75):
            return p0, v0[i], w0[i], A, Q, net, dict(hits=int(h[i]), rattle=float(np.nan_to_num(dur[i])), first=float(np.nan_to_num(e["first"][i])))
    raise SystemExit(f"no launch for {s}")


def main(work, only=None):
    os.makedirs(work, exist_ok=True)
    for s in performances():
        if only and s["id"] not in only:
            continue
        p0, v0, w0, A, Q, net, info = choose(s)
        o, B = L.spot_frame(s["spot"])
        np.savez(f"{work}/plan-{s['id']:02d}.npz", p0=p0, v0=v0, w0=w0, ball=A, spin=Q, net=net, v0_local=B.T @ v0,
                 meta=json.dumps(dict(s, **info)))
        print(s["id"], s["outcome"], s["film"], s["kind"], info, "rim t", round(s["prm"]["tr"] + info["first"], 2), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], [int(a) for a in sys.argv[2].split(",")] if len(sys.argv) > 2 else None)
