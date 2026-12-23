"""Anonymous shooter: CC0 MakeHuman base mesh, posed analytically (numpy only).

Local frame: X forward (to the hoop), Y left, Z up, origin on the floor between the feet.
solve(params) returns skinned vertices for every frame plus the ball path up to release.
"""
import gzip, json, os
import numpy as np
from scipy.interpolate import PchipInterpolator

DATA = os.environ.get("ANNY_DATA", "/tmp/film/dl/ax/anny/data/mpfb2")
R_BALL = 0.121
FPS = 30
HEIGHT = 1.88


def norm(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def frame(d, h):
    d = norm(d)
    h = norm(h - d * np.dot(d, h))
    return np.stack([d, h, np.cross(d, h)], 1)


def rot(axis, deg):
    a = np.radians(deg)
    x, y, z = norm(np.asarray(axis, float))
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K


def _target(path, n):
    d = np.zeros((n, 3))
    with gzip.open(path, "rt") as f:
        for line in f:
            p = line.split()
            if len(p) == 4 and p[0][0] != "#":
                d[int(p[0])] = [float(x) for x in p[1:]]
    return d


class Body:
    def __init__(self):
        V, F, groups, g = [], [], [], ""
        for line in open(f"{DATA}/3dobjs/base.obj"):
            if line.startswith("v "):
                V.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("g "):
                g = line.split()[1]
            elif line.startswith("f "):
                F.append([int(p.split("/")[0]) - 1 for p in line.split()[1:]])
                groups.append(g)
        V = np.array(V)
        n = len(V)
        T = f"{DATA}/targets/macrodetails/"
        for w, t in [
            (1 / 3, "african-male-young"), (1 / 3, "asian-male-young"), (1 / 3, "caucasian-male-young"),
            (0.55, "universal-male-young-averagemuscle-averageweight"),
            (0.45, "universal-male-young-maxmuscle-minweight"),
            (0.5, "height/male-young-averagemuscle-averageweight-maxheight"),
            (0.6, "proportions/male-young-averagemuscle-averageweight-idealproportions"),
        ]:
            V += w * _target(T + t + ".target.gz", n)
        V = np.stack([V[:, 2], V[:, 0], V[:, 1]], 1)  # y-up facing +z -> X fwd, Y left, Z up
        body = V[:13380]
        s = HEIGHT / np.ptp(body[:, 2])
        V = (V - [0, 0, body[:, 2].min()]) * s
        self.V, self.faces, self.groups = V, F, np.array(groups)
        rig = json.load(open(f"{DATA}/rigs/standard/rig.mixamo.json"))["bones"]
        P = lambda n: n.replace("mixamorig:", "")
        self.names = [P(k) for k in rig]
        self.ix = {k: i for i, k in enumerate(self.names)}
        cubes = json.load(open(f"{DATA}/mesh_metadata/basemesh_vertex_groups.json"))

        def pos(b):
            if b["strategy"] in ("MEAN", "VERTEX"):
                ids = b.get("vertex_indices") or [b["vertex_index"]]
                return V[ids].mean(0)
            r = cubes[b["cube_name"]]
            return np.concatenate([V[a:e + 1] for a, e in r]).mean(0)

        self.head = {P(k): pos(b["head"]) for k, b in rig.items()}
        self.tail = {P(k): pos(b["tail"]) for k, b in rig.items()}
        self.parent = {P(k): P(b["parent"]) for k, b in rig.items()}
        W = np.zeros((n, len(self.names)))
        for k, ws in json.load(open(f"{DATA}/rigs/standard/weights.mixamo.json"))["weights"].items():
            if P(k) in self.ix:
                a = np.array(ws)
                W[a[:, 0].astype(int), self.ix[P(k)]] = a[:, 1]
        self.W = W / np.maximum(W.sum(1, keepdims=True), 1e-9)

    # ---- dual quaternion skinning (keeps shoulders and wrists from collapsing) ----
    def skin(self, R, p, verts=None):
        from scipy.spatial.transform import Rotation
        ids = slice(None) if verts is None else verts
        V, W = self.V[ids], self.W[ids]
        q = Rotation.from_matrix(np.stack([R[n] for n in self.names])).as_quat()  # xyzw
        q[np.dot(q, q[self.ix["Spine1"]]) < 0] *= -1
        for n in self.names:  # keep each child in its parent's hemisphere
            if self.parent[n] and np.dot(q[self.ix[n]], q[self.ix[self.parent[n]]]) < 0:
                q[self.ix[n]] *= -1
        t = np.stack([p[n] - R[n] @ self.head[n] for n in self.names])
        qv, qw = q[:, :3], q[:, 3:]
        dv = 0.5 * (t * qw + np.cross(t, qv))
        dw = -0.5 * np.sum(t * qv, 1, keepdims=True)
        rv, rw, ev, ew = W @ qv, W @ qw, W @ dv, W @ dw
        L = np.sqrt((rv ** 2).sum(1, keepdims=True) + rw ** 2)
        rv, rw, ev, ew = rv / L, rw / L, ev / L, ew / L
        out = V + 2 * np.cross(rv, np.cross(rv, V) + rw * V)
        return out + 2 * (rw * ev - ew * rv + np.cross(rv, ev))


def ik(a, b, L1, L2, pole):
    """Two-bone IK; returns the middle joint and the (possibly clamped) end."""
    d = b - a
    D = np.linalg.norm(d)
    u = d / D
    D2 = np.clip(D, abs(L1 - L2) + 1e-3, (L1 + L2) * 0.997)
    x = (L1 ** 2 - L2 ** 2 + D2 ** 2) / (2 * D2)
    h = np.sqrt(max(L1 ** 2 - x ** 2, 0))
    pd = norm(pole - u * np.dot(pole, u))
    return a + u * x + pd * h, a + u * D2


DEFAULT = dict(tr=0.72, dur=2.6, jump=0.13, dip=0.19, relz=2.30, relx=0.36, rely=-0.15, setz=1.92,
               yaw=14.0, hold=1.0, dipball=0.95)


def spline(keys):
    k = np.array([[a] + list(np.atleast_1d(b)) for a, b in keys], float)
    f = PchipInterpolator(k[:, 0], k[:, 1:], axis=0)
    return lambda t: f(np.clip(t, k[0, 0], k[-1, 0]))


def solve(body, v0, prm=None, times=None, verts=None):
    """v0: ball velocity at release (local). Returns (frames of verts, ball centre path, skeleton)."""
    q = dict(DEFAULT, **(prm or {}))
    H, T = body.head, q["tr"]
    if times is None:
        times = np.arange(int(round(q["dur"] * FPS))) / FPS
    rel = np.array([q["relx"], q["rely"], q["relz"] + q["jump"] * 0.86])
    setp = np.array([0.20, -0.15, q["setz"] + 0.02])
    tset = -0.17
    ballk = spline([(-0.80, [0.36, -0.04, 1.14]), (-0.66, [0.36, -0.05, 1.13]), (-0.44, [0.33, -0.08, q["dipball"]]),
                    (-0.30, [0.30, -0.11, 1.30]), (tset, setp), (0, rel)])
    vset = np.array([0.0, 0.0, 2.2])

    def ball(t):
        if t <= tset:
            return ballk(t)
        if t <= 0:  # Hermite from the set point into the release velocity
            s, h = (t - tset) / -tset, -tset
            return ((2 * s**3 - 3 * s**2 + 1) * setp + (s**3 - 2 * s**2 + s) * h * vset
                    + (-2 * s**3 + 3 * s**2) * rel + (s**3 - s**2) * h * v0)
        return rel + v0 * t + np.array([0, 0, -4.905]) * t * t

    tau = np.sqrt(2 * q["jump"] / 9.81)
    toff = -tau * 0.63
    air = lambda t: q["jump"] - 4.905 * (t - toff - tau) ** 2 if toff < t < toff + 2 * tau else 0.0
    tl = toff + 2 * tau
    drop = spline([(-0.80, 0.075), (-0.66, 0.085), (-0.42, q["dip"]), (-0.26, 0.09), (toff, 0.0), (tl, 0.012),
                   (tl + 0.11, 0.085), (tl + 0.38, 0.035), (2.0, 0.03)])
    lean = spline([(-0.80, 17), (-0.66, 18), (-0.42, 25), (-0.2, 9), (0, 1), (0.3, 5), (0.8, 4), (2, 3)])
    heel = spline([(-0.80, 0), (-0.40, 4), (-0.22, 16), (toff, 40), (toff + tau, 34), (tl, 14), (tl + 0.09, 0), (2, 0)])
    look = spline([(-0.80, -14), (-0.4, -12), (0, -24), (0.35, -27), (0.95, -20), (1.4, -8), (2, -4)])
    clav = spline([(-0.80, 4), (-0.35, 8), (tset, 24), (0, 34), (q["hold"], 31), (q["hold"] + 0.6, 6), (3, 4)])
    # right (shooting) hand: palm normal n and finger direction f
    rn = spline([(-0.80, [0.42, 0.62, 0.45]), (-0.44, [0.45, 0.50, 0.65]), (-0.28, [0.35, 0.2, 0.9]),
                 (tset, [0.30, 0.03, 0.95]), (-0.07, [0.50, 0.02, 0.86]), (0, [0.80, 0.0, 0.58]),
                 (0.06, [0.86, 0.02, -0.5]), (0.12, [0.45, 0.04, -0.9]), (3, [0.42, 0.06, -0.9])])
    rf = spline([(-0.80, [0.85, -0.15, -0.35]), (-0.44, [0.8, -0.3, -0.25]), (-0.28, [0.0, -0.75, 0.3]),
                 (tset, [-0.85, -0.2, 0.40]), (-0.07, [-0.6, -0.1, 0.75]), (0, [-0.35, 0, 0.94]),
                 (0.06, [0.6, 0.0, 0.8]), (0.12, [0.88, 0.02, -0.42]), (3, [0.86, 0.04, -0.46])])
    ln = spline([(-0.80, [0.40, -0.85, 0.15]), (-0.40, [0.30, -0.95, 0.15]), (tset, [0.1, -1, 0.05]),
                 (0, [0.05, -1, -0.05]), (0.3, [0.2, -0.95, -0.2]), (1.6, [0.0, -1, 0.0]), (3, [0, -1, 0])])
    lf = spline([(-0.80, [0.85, 0.3, 0.05]), (-0.40, [0.75, 0.2, 0.45]), (tset, [0.25, 0.1, 0.95]),
                 (0, [0.35, 0.05, 0.92]), (0.3, [0.6, 0, 0.75]), (1.6, [0.75, 0, -0.5]), (3, [0.6, 0, -0.8])])
    curl = spline([(-0.80, 17), (0, 14), (0.1, 16), (0.3, 20), (3, 26)])

    out, path, skel = [], [], []
    Lt = np.linalg.norm(H["LeftLeg"] - H["LeftUpLeg"])
    Ls = np.linalg.norm(H["LeftFoot"] - H["LeftLeg"])
    La = np.linalg.norm(H["LeftForeArm"] - H["LeftArm"])
    Lf = np.linalg.norm(H["LeftHand"] - H["LeftForeArm"])
    for t0 in times:
        t = t0 - T
        R, p = {}, {}
        yaw = rot([0, 0, 1], q["yaw"] * float(spline([(-0.8, 1), (-0.3, 1), (0.1, 0.45), (3, 0.6)])(t)[0]))
        dz = float(drop(t)[0])
        L = float(lean(t)[0])
        hp = float(heel(t)[0])
        up = float(air(t))
        # pelvis: sits back as it drops
        R["Hips"] = yaw @ rot([0, 1, 0], L * 0.55)
        # heel lift raises the ankles, legs keep a little bend
        lift = 0.17 * np.sin(np.radians(hp)) * 0.8
        p["Hips"] = np.array([-0.02 - 0.55 * dz, 0.0, H["Hips"][2] - dz - 0.012 + up + lift])
        cur = {"Spine": 0.25, "Spine1": 0.25, "Spine2": 0.1}
        for b in ("Spine", "Spine1", "Spine2"):
            R[b] = R[body.parent[b]] @ rot([0, 1, 0], L * cur[b] * 1.3 - (2.5 if t > -0.2 else 0) * 0)
        gaze = rot([0, 0, 1], 0.0) @ rot([0, 1, 0], float(look(t)[0]))
        R["Head"] = gaze
        R["Neck"] = rot([0, 0, 1], q["yaw"] * 0.35) @ rot([0, 1, 0], 0.5 * float(look(t)[0]) + 0.4 * L)
        order = ["Spine", "Spine1", "Spine2", "Neck", "Head"]

        def child(b):
            a = body.parent[b]
            p[b] = p[a] + R[a] @ (H[b] - H[a])
        for b in order:
            child(b)
        # legs
        for side, sg in (("Left", 1), ("Right", -1)):
            child(side + "UpLeg")
            stagger = 0.035 if sg < 0 else -0.045
            foot0 = np.array([stagger, sg * 0.135, 0])
            toe = 5 + sg * 6  # feet nearly parallel, slightly open to the left
            Rf = rot([0, 0, 1], toe) @ rot([0, 1, 0], hp)
            ball_rest = np.array([H[side + "ToeBase"][0], H[side + "Foot"][1], 0.0])
            ank_off = H[side + "Foot"] - ball_rest
            ank = foot0 + rot([0, 0, 1], toe) @ (np.array([0.10, 0, 0])) + Rf @ ank_off + [0, 0, up]
            hip = p[side + "UpLeg"]
            knee, ank = ik(hip, ank, Lt, Ls, rot([0, 0, 1], toe) @ np.array([1.0, 0.10 * sg, 0]))
            hinge = np.cross(knee - hip, ank - knee)
            if np.linalg.norm(hinge) < 1e-3:
                hinge = np.array([0, 1.0, 0])
            for b, a, e in ((side + "UpLeg", hip, knee), (side + "Leg", knee, ank)):
                tb = side + ("Leg" if b.endswith("UpLeg") else "Foot")
                R[b] = frame(e - a, hinge) @ frame(H[tb] - H[b], np.array([0, 1.0, 0])).T
                p[b] = a
            R[side + "Foot"], p[side + "Foot"] = Rf, ank
            R[side + "ToeBase"] = rot([0, 0, 1], toe) @ rot([0, 1, 0], hp * 0.25 if up < 0.02 else hp * 0.8)
            child(side + "ToeBase")
        # arms
        B = ball(min(t, 0.0))
        for side, sg, nk, fk in (("Right", -1, rn, rf), ("Left", 1, ln, lf)):
            cl = float(clav(t)[0]) * (1 if sg < 0 else 0.8)
            R[side + "Shoulder"] = R["Spine2"] @ rot([0, 0, 1], -sg * cl * 0.35) @ rot([1, 0, 0], sg * cl)
            child(side + "Shoulder"); child(side + "Arm")
            sh = p[side + "Arm"]
            n = norm(nk(t)); f = fk(t); f = norm(f - n * np.dot(f, n))
            grip = B - n * (R_BALL + 0.022) - f * 0.092
            if sg < 0 and t > 0:
                # follow-through: arm stays long toward the rim, then comes down late
                e0 = norm(grip - sh) if t < 1e-6 else None
                hold = q["hold"]
                el = float(spline([(0, 0), (0.12, 1), (hold, 1), (hold + 0.65, 2), (3, 2.1)])(t)[0])
                gr0 = ball(0.0) - norm(rn(0)) * (R_BALL + 0.022)
                fr = rf(0); nr = norm(rn(0)); gr0 = gr0 - norm(fr - nr * np.dot(fr, nr)) * 0.092
                sh0 = np.array([0.02, -0.21, 1.62 + q["jump"] * 0.86])
                d0 = gr0 - sh0
                ext = norm(np.array([0.52, 0.03, 0.85])) * (La + Lf) * 0.985
                low = np.array([0.30, -0.07, -0.18])
                off = d0 + (ext - d0) * min(el, 1) + (low - ext) * max(el - 1, 0)
                grip = sh + off
            if sg > 0 and t > -0.03:
                a = float(spline([(-0.03, 0), (0.18, 1), (0.75, 1.2), (1.5, 2), (3, 2.1)])(t)[0])
                g0 = ball(-0.03) - norm(ln(-0.03)) * (R_BALL + 0.022) - norm(lf(-0.03)) * 0.092
                hi = np.array([0.30, 0.0, 0.26]) + sh
                lo = np.array([0.24, 0.05, -0.24]) + sh
                grip = g0 + (hi - g0) * min(a, 1) + (lo - hi) * max(a - 1, 0)
                if a < 1:
                    n = norm(n + np.array([0, 0.0, 0]))
            pole = np.array([0.30, sg * 0.35, -1.0]) if t < -0.25 else np.array([0.75, sg * 0.22, -1.0])
            if t < -0.25:
                pole = np.array([-0.45, sg * 0.45, -1.0])
            blend = np.clip((t + 0.45) / 0.27, 0, 1); blend = blend * blend * (3 - 2 * blend)
            back = float(spline([(0.9, 0), (1.6, 1), (3, 1)])(t)[0])
            pole = (1 - blend) * np.array([-0.45, sg * 0.45, -1.0]) + blend * np.array([0.8, sg * (0.10 if sg < 0 else 0.5), -1.0])
            if sg > 0:
                rel_k = np.clip(t / 0.25, 0, 1)
                pole = pole * (1 - rel_k) + rel_k * np.array([0.10, 0.55, -1.0])
            pole = pole * (1 - back) + back * np.array([-0.3, sg * 0.3, -1.0])
            elb, wr = ik(sh, grip, La, Lf, pole)
            hinge = np.cross(elb - sh, wr - elb)
            h0 = norm(np.cross(H[side + "ForeArm"] - H[side + "Arm"], H[side + "Hand"] - H[side + "ForeArm"]))
            w0 = H[side + "Hand"]
            n0 = -sg * norm(np.cross(H[side + "HandIndex1"] - w0, H[side + "HandPinky1"] - w0))
            f0 = norm(H[side + "HandMiddle1"] - w0)
            R[side + "Arm"] = frame(elb - sh, hinge) @ frame(H[side + "ForeArm"] - H[side + "Arm"], h0).T
            p[side + "ForeArm"] = elb
            Rh = frame(f, n) @ frame(f0, n0).T
            fd = wr - elb
            base = frame(fd, hinge) @ frame(H[side + "Hand"] - H[side + "ForeArm"], h0).T
            # share the hand's twist with the forearm
            rel_ = base.T @ Rh
            ax = norm(H[side + "Hand"] - H[side + "ForeArm"])
            ref = h0; v = rel_ @ ref; v = v - ax * np.dot(v, ax)
            tw = np.degrees(np.arctan2(np.dot(np.cross(ref, v), ax), np.dot(ref, v)))
            tw = np.clip((tw + 180) % 360 - 180, -120, 120)
            R[side + "ForeArm"] = base @ rot(ax, tw * 0.55)
            R[side + "Hand"], p[side + "Hand"] = Rh, wr
            c = float(curl(t)[0])
            for i, nm in enumerate(["Index", "Middle", "Ring", "Pinky"]):
                spread = (1.2 - i) * 6.0 * (1 if t < 0.05 else 0.6)
                for k in (1, 2, 3):
                    b = f"{side}Hand{nm}{k}"
                    a = body.parent[b]
                    q0 = rot(np.cross(f0, n0), c * (0.7 if k == 1 else 1.0))
                    if k == 1:
                        q0 = rot(n0, spread * (1 if sg < 0 else -1)) @ q0
                    R[b] = R[a] @ q0
                    child(b)
            for k in (1, 2, 3):
                b = f"{side}HandThumb{k}"
                R[b] = R[body.parent[b]] @ rot(np.cross(f0, n0), [0, -6, 6, 6][k])
                child(b)
        for b in body.names:
            if b not in R:
                R[b] = R[body.parent[b]]; child(b)
        out.append(body.skin(R, p, verts).astype(np.float32))
        path.append(ball(t))
        skel.append((dict(p), R))
    return np.array(out), np.array(path), skel


if __name__ == "__main__":
    b = Body()
    v, path, sk = solve(b, np.array([4.4, 0, 5.6]))
    print(v.shape, np.ptp(b.V[:13380], axis=0), {k: b.head[k].round(3).tolist() for k in ("Hips", "LeftArm", "LeftHand", "LeftFoot", "LeftToeBase", "LeftUpLeg", "RightHand")})
