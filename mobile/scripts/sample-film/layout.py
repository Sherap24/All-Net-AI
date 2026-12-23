"""Camera, court and shooting spots shared by the planner and the renderer."""
import numpy as np

W, H = 720, 1280
CAM = np.array([-3.95, -7.75, 1.0])       # phone propped low, off to the shooter's right
AIM = np.array([-1.70, 0.0, 0.62])
FOCAL = 0.89                              # in frame heights (about a phone's main lens)
SPOTS = [np.array([-3.66, -0.80]), np.array([-3.50, 1.45]), np.array([-3.22, -1.98])]


def axes():
    f = AIM - CAM; f = f / np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
    return r, np.cross(r, f), f


def project(P):
    """World to normalised frame coordinates (x right, y down, both 0..1) and depth."""
    r, u, f = axes()
    d = np.atleast_2d(P) - CAM
    z = d @ f
    return np.stack([0.5 + (d @ r) / z * FOCAL * H / W, 0.5 - (d @ u) / z * FOCAL, z], 1)


def spot_frame(i):
    o = np.array([*SPOTS[i], 0.0])
    x = -o / np.linalg.norm(o)
    y = np.cross([0, 0, 1.0], x)
    return o, np.stack([x, y, [0, 0, 1.0]], 1)   # columns: local axes in world


if __name__ == "__main__":
    pr = lambda n, p: print(n, project(np.array(p, float))[0].round(3))
    pr("rim", [0, 0, 3.05]); pr("rimL", [-.2286, 0, 3.05]); pr("rimR", [.2286, 0, 3.05])
    for y in (-.915, .915):
        for z in (2.9, 3.97):
            pr("board", [.38, y, z])
    pr("pole", [1.3, 0, 0]); pr("underrim", [0, 0, 0]); pr('horizon', [-1.46, 60, 1.05])
    for i in range(3):
        o, B = spot_frame(i)
        for n, l in (("foot", [0, 0, 0]), ("back", [-.3, 0, 1]), ("head", [0, 0, 1.88]), ("release", [.36, -.15, 2.42])):
            pr(f"spot{i} {n}", o + B @ np.array(l))
        a = o + B @ np.array([.36, -.15, 2.42])
        pr("  apex", (a * [.45, .45, 0]) + [0, 0, 4.0])
