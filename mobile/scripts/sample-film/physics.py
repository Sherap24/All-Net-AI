"""Ball, rim, backboard and net physics. World frame: rim centre at (0, 0, 3.05), board at +x."""
import numpy as np

R, M, G = 0.121, 0.62, 9.81
RIM_R, RIM_T, RIM_Z = 0.2286 + 0.0085, 0.0085, 3.05
BOARD_X = 0.2286 + 0.152
BOARD = (0.915, 2.90, 3.97)  # half width, bottom, top


def _bounce(p, v, w, n, depth, hit, e, mu):
    """Impulse with friction for a hollow sphere; arrays (N,3); n points from the surface to the ball."""
    vn = np.sum(v * n, 1)
    act = hit & (vn < 0)
    if not act.any():
        p += np.where(hit, depth, 0)[:, None] * n
        return act
    rc = -R * n
    vc = v + np.cross(w, rc)
    vt = vc - np.sum(vc * n, 1)[:, None] * n
    s = np.linalg.norm(vt, axis=1) + 1e-9
    jn = -(1 + e) * vn
    jt = np.minimum(mu * jn, s / 2.5)  # 1/(1+m r^2/I) with I = 2/3 m r^2
    dv = jn[:, None] * n - (jt / s)[:, None] * vt
    dv = np.where(act[:, None], dv, 0)
    v += dv
    w += np.cross(rc, dv) / (2 / 3 * R * R)
    p += np.where(hit, depth, 0)[:, None] * n
    return act


def solids(p, v, w, log=None, t=0.0):
    # rim torus
    rho = np.hypot(p[:, 0], p[:, 1]) + 1e-9
    q = np.stack([p[:, 0] / rho * RIM_R, p[:, 1] / rho * RIM_R, np.full(len(p), RIM_Z)], 1)
    d = p - q; L = np.linalg.norm(d, axis=1) + 1e-9
    dep = R + RIM_T - L
    a = _bounce(p, v, w, d / L[:, None], dep, dep > 0, 0.50, 0.45)
    if log is not None:
        log.append(("rim", t, a, q[:, 0].copy()))
    # bracket between rim and board
    qx = np.clip(p[:, 0], RIM_R, BOARD_X)
    q = np.stack([qx, np.clip(p[:, 1], -.05, .05), np.full(len(p), RIM_Z - 0.02)], 1)
    d = p - q; L = np.linalg.norm(d, axis=1) + 1e-9
    dep = R + 0.02 - L
    a = _bounce(p, v, w, d / L[:, None], dep, (dep > 0) & (p[:, 0] > 0.15), 0.45, 0.4)
    # board (box, 3 cm thick)
    q = np.stack([np.clip(p[:, 0], BOARD_X, BOARD_X + .03), np.clip(p[:, 1], -BOARD[0], BOARD[0]),
                  np.clip(p[:, 2], BOARD[1], BOARD[2])], 1)
    d = p - q; L = np.linalg.norm(d, axis=1) + 1e-9
    dep = R - L
    a = _bounce(p, v, w, d / L[:, None], dep, dep > 0, 0.70, 0.35)
    if log is not None:
        log.append(("board", t, a, None))
    n = np.tile([0.0, 0, 1], (len(p), 1))
    a = _bounce(p, v, w, n, R - p[:, 2], p[:, 2] < R, 0.74, 0.5)
    return a


class Net:
    ROWS, COLS = 8, 12
    K, C, HK, G1, VM = 230, 6.0, 0.05, 0.03, 4.8  # home pull, damping, hoop stiffness, cord cling, speed cap

    def __init__(self):
        r = np.array([.2286, .212, .192, .172, .155, .143, .135, .131])
        z = -np.array([0.012, .058, .112, .168, .226, .286, .346, .400])
        P = []
        for j in range(self.ROWS):
            a = (np.arange(self.COLS) + 0.5 * (j % 2)) / self.COLS * 2 * np.pi
            P.append(np.stack([r[j] * np.cos(a), r[j] * np.sin(a), np.full(len(a), RIM_Z + z[j])], 1))
        self.x = np.concatenate(P); self.v = np.zeros_like(self.x)
        E = []
        C = self.COLS
        for j in range(self.ROWS - 1):
            for i in range(C):
                a = j * C + i
                E += [(a, (j + 1) * C + i), (a, (j + 1) * C + ((i - 1) % C if j % 2 == 0 else (i + 1) % C))]
        self.E = np.array(E)
        self.L = np.linalg.norm(self.x[self.E[:, 0]] - self.x[self.E[:, 1]], axis=1) * 1.01
        # light hoop springs stand in for knots, so the net keeps its tube shape
        H = [(j * C + i, j * C + (i + 1) % C) for j in range(1, self.ROWS) for i in range(C)]
        self.H = np.array(H)
        self.LH = np.linalg.norm(self.x[self.H[:, 0]] - self.x[self.H[:, 1]], axis=1)
        self.free = np.ones(len(self.x)); self.free[:C] = 0
        self.home = self.x.copy()
        self.m = 0.0016

    def step(self, dt, p, v, w):
        f = self.free[:, None]
        self.v[:, 2] -= G * dt
        self.v *= np.exp(-self.C * dt)
        self.v += (self.home - self.x) * self.K * dt
        x0 = self.x.copy()
        self.x += self.v * dt * f
        for _ in range(8):
            for E, L, k, slack in ((self.E, self.L, 0.5, True), (self.H, self.LH, self.HK, False)):
                a, b = E[:, 0], E[:, 1]
                d = self.x[b] - self.x[a]
                l = np.linalg.norm(d, axis=1) + 1e-9
                c = (l - L)
                if slack:
                    c = np.where(c > 0, c, c * 0.06)  # cord pulls, hardly pushes
                wa, wb = self.free[a], self.free[b]
                s = (c / l / np.maximum(wa + wb, 1) * 2 * k)[:, None] * d
                np.add.at(self.x, a, s * wa[:, None] * .5)
                np.add.at(self.x, b, -s * wb[:, None] * .5)
            if p is not None:
                d = self.x - p[0]
                l = np.linalg.norm(d, axis=1) + 1e-9
                pen = np.maximum(R + 0.005 - l, 0) * self.free
                push = (pen / l)[:, None] * d
                self.x += push
                # reaction and cord drag on the ball
                v[0] -= np.clip(push.sum(0) * self.m / M / dt * 0.9, -.25, .25)
        self.v = (self.x - x0) / dt
        if p is not None:
            touch = np.linalg.norm(self.x - p[0], axis=1) < R + 0.007
            if touch.any():
                rel = v[0] - self.v[touch].mean(0)
                k = min(touch.sum() / 12, 1.5) * 5.5 * dt
                v[0] -= rel * k * np.array([4.0, 4.0, 0.8])
                self.v[touch] += rel * self.G1 * (dt * 600)
        s = np.linalg.norm(self.v, axis=1, keepdims=True)
        self.v *= np.minimum(1, self.VM / np.maximum(s, 1e-9))


def search(p0, v0, w0, T, dt=1 / 600):
    """Simulate N launches at once without the net; returns classification arrays."""
    p, v, w = p0.copy(), v0.copy(), w0.copy()
    N = len(p)
    inside = np.zeros(N, bool); tcross = np.full(N, np.nan); made = np.zeros(N, bool)
    first = np.full(N, np.nan); firstx = np.full(N, np.nan); hits = np.zeros(N, int); last = np.full(N, np.nan)
    board = np.zeros(N, bool); boardfirst = np.zeros(N, bool)
    lastbump = np.full(N, -1.0)
    tr = np.empty((int(T / dt) // 20 + 1, N, 3)); k = 0
    zmax = p[:, 2].copy()
    for i in range(int(T / dt)):
        if i % 20 == 0:
            tr[k] = p; k += 1
        t = i * dt
        z0 = p[:, 2].copy()
        v[:, 2] -= G * dt; v -= v * np.linalg.norm(v, axis=1, keepdims=True) * 0.0085 * dt
        p += v * dt
        lg = []
        solids(p, v, w, lg, t)
        rim, brd = lg[0][2], lg[1][2]
        rho = np.hypot(p[:, 0], p[:, 1])
        new = rim & (t - lastbump > 0.03)
        hits += new; lastbump[rim] = t
        f = rim & np.isnan(first); first[f] = t; firstx[f] = lg[0][3][f]; last[rim] = t
        boardfirst |= brd & np.isnan(first) & ~board; board |= brd
        cr = (z0 >= RIM_Z) & (p[:, 2] < RIM_Z) & (rho < RIM_R)
        tcross[cr] = t; inside |= cr
        made |= inside & (p[:, 2] < RIM_Z - 0.12) & (rho < RIM_R)
        drag = inside & (rho < .22) & (p[:, 2] < RIM_Z) & (p[:, 2] > RIM_Z - .42)
        v[drag] *= np.exp(-3.5 * dt)
        v[drag, 0:2] *= np.exp(-7 * dt)
        zmax = np.maximum(zmax, p[:, 2])
    return dict(made=made, tcross=tcross, first=first, firstx=firstx, last=last, hits=hits, board=board,
                boardfirst=boardfirst, tr=tr[:k], zmax=zmax)


def play(p0, v0, w0, tr, T, fps=30, sub=40, warm=0.7):
    """One launch with the full net. Returns per-frame ball centre, spin rotation and net nodes.
    Two samples per frame (frame and half-frame) are kept for motion blur."""
    from scipy.spatial.transform import Rotation as Ro
    net = Net(); dt = 1 / (fps * sub)
    for _ in range(int(warm / dt)):
        net.step(dt, None, None, None)
    p, v, w = p0[None].copy(), v0[None].copy(), w0[None].copy()
    q = Ro.identity()
    P, Q, X = [], [], []
    launched = False
    for i in range(int(T * fps) * sub + 1):
        t = i * dt
        if i % sub == 0:
            P.append(p[0].copy()); Q.append(q.as_quat()); X.append(net.x.copy())
        if t >= tr:
            v[:, 2] -= G * dt; v -= v * np.linalg.norm(v) * 0.0085 * dt
            p += v * dt
            solids(p, v, w)
            q = Ro.from_rotvec(w[0] * dt) * q
        near = abs(p[0, 2] - 2.85) < .5 and np.hypot(p[0, 0], p[0, 1]) < .5 and t > tr + .2
        if near:
            net.step(dt, p, v, w)
        else:
            net.step(dt, None, None, None)
    return np.array(P), np.array(Q), np.array(X)


if __name__ == "__main__":
    import time
    t = time.time()
    P, Q, X = play(np.array([-3.9, 0, 2.42]), np.array([4.35, 0, 5.36]), np.array([0, -14., 0]), .72, 2.6)
    print(time.time() - t)
    for a in range(20, 78, 3):
        print(a, P[a].round(2), np.abs(X[a] - X[0]).max().round(3), np.hypot(*X[a][-12:, :2].T).mean().round(3), X[a][-12:, 2].mean().round(3))
