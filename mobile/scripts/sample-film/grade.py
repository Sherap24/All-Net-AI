"""Composite the layers over the plate and grade them: haze, bloom, filmic curve, vignette, grain."""
import cv2, numpy as np
import OpenEXR
import layout as L


def read(p):
    with OpenEXR.File(p) as f:
        c = f.channels()
        for k in ("RGB", "RGBA"):
            if k in c:
                return c[k].pixels[:, :, :3].astype(np.float32)
        return np.stack([c[x].pixels for x in "RGB"], 2).astype(np.float32)


def haze(w, h, cam=True):
    """Light shaft from the lamp above the frame down to the pool, and one toward the hoop."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    x /= w; y /= h
    out = np.zeros((h, w, 3), np.float32)
    top = L.project(np.array([[-2.0, 2.4, 7.6]]))[0]
    t = np.radians(np.arange(0, 360, 4)); R = 2.9
    ring = L.project(np.stack([-2.75 + R * np.cos(t), -.75 + R * np.sin(t) * 1.05, 0 * t], 1))
    l, r = ring[ring[:, 0].argmin()], ring[ring[:, 0].argmax()]
    k = np.clip((y - top[1]) / (l[1] - top[1]), 0, 1.2)
    xl, xr = top[0] + (l[0] - top[0]) * k, top[0] + (r[0] - top[0]) * k
    c, half = (xl + xr) / 2, np.maximum((xr - xl) / 2, 1e-3)
    u = np.clip(1 - ((x - c) / half) ** 2, 0, 1) ** .8
    fade = np.clip(1.15 - k, 0, 1) ** 1.3 * np.clip((l[1] + .02 - y) / .10, 0, 1)
    out += (u * fade)[..., None] * np.array([1.0, .70, .42], np.float32) * .020
    return cv2.GaussianBlur(out, (0, 0), w / 90)


def tone(x, exposure=1.0):
    x = np.maximum(x, 0) * exposure
    a, b, c, d, e = 2.51, .03, 2.43, .59, .14           # filmic curve (ACES fit)
    y = np.clip(x * (a * x + b) / (x * (c * x + d) + e), 0, 1)
    y = np.where(y <= .0031308, 12.92 * y, 1.055 * np.maximum(y, 1e-6) ** (1 / 2.4) - .055)
    return y


class Grade:
    def __init__(self, w=L.W, h=L.H, seed=0, exposure=1.0, shaft=True):
        self.w, self.h, self.e = w, h, exposure
        self.hz = haze(w, h) if shaft else 0
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.hypot((x / w - .5) * .9, (y / h - .42) * 1.05)
        self.vig = (1 - .55 * np.clip(d - .25, 0, 1) ** 1.4)[..., None]
        r = np.random.default_rng(seed)
        g = r.normal(size=(h + 64, w + 64)).astype(np.float32)
        g = cv2.GaussianBlur(g, (0, 0), .8); self.g = g / g.std()
        self.r = r

    def __call__(self, lin, grain=.010, moving=.35):
        x = (lin + self.hz) * self.vig
        hot = np.maximum(x - .35, 0)
        s = self.w / 720
        x = x + cv2.GaussianBlur(hot, (0, 0), 5 * s) * .12 + cv2.GaussianBlur(hot, (0, 0), 26 * s) * .10
        y = tone(x, self.e)
        lum = y.mean(2, keepdims=True)
        # cool blacks, warm lights; floor of the blacks sits on the app's #0B0D10
        y = y + (1 - lum) ** 6 * np.array([.036, .043, .054], np.float32)
        a, b = self.r.integers(0, 64, 2)
        n = self.g[:self.h, :self.w] * (1 - moving) + self.g[a:a + self.h, b:b + self.w] * moving
        y = y + n[..., None] * grain * (.35 + 1.3 * np.sqrt(np.clip(lum, 0, 1)) * (1 - lum))
        return (np.clip(y, 0, 1) * 255 + .5).astype(np.uint8)
