// Follows the rim while the camera moves. The same steps as RimFollower.kt, for running on a computer.
// Pictures are brightness only, one byte a pixel. A place is where the rim is: x and y of its middle and k, its
// width, in pixels; a is how far the camera is turned, in radians.

/** The surroundings that are remembered, in rim widths. More above, because people move about below. */
const SIDE = 4.5;
const UP = 4;
const DOWN = 2.5;
/** Points a rim width, from a rough look to a fine one. */
const POINTS = [2, 3, 6];
const SPOTS = POINTS.map((n) => {
  const out = [];
  for (let j = 0; j <= Math.round((UP + DOWN) * n); j++) for (let i = 0; i <= Math.round(2 * SIDE * n); i++) out.push([i / n - SIDE, j / n - UP]);
  return out;
});
/** Pictures are made smaller until the rim is about this many pixels wide. */
const RIM_PX = 11;
/** How well the surroundings must match, from -1 to 1. Stricter when the rim was out of view. */
const MATCH = 0.6;
const MATCH_AGAIN = 0.8;
const FINE = 0.85;
/** Remember how it looks now when it has changed this much, as when walking closer. */
const NEW_VIEW = 0.82;
const CLEAR_ENOUGH = 0.7;
const MOST_VIEWS = 12;
/** This many pictures without the rim, and it is looked for everywhere. */
const PATIENCE = 6;
/** That takes long, so only in every so many pictures. */
const SEARCH_EVERY = 5;
/** How much of the surroundings must be in the picture. */
const PART = 0.35;
const PART_AGAIN = 0.6;
/** From one picture to the next the rim moves less than this many rim widths, and its size changes less than this. */
const JUMP = 2.5;
const GROWTH = 0.1;
/** Smaller moves than this, in rim widths, are not the camera. */
const STILL = 0.03;
const STILL_SIZE = 0.015;
const STILL_TURN = 0.012;
/** After a move, how long until the camera counts as still. */
export const CALM_S = 1.5;
/** A camera on a stand is trusted to stay where it was for this long while something hides the rim. */
const COVERED_S = 3;
const NUDGE = 0.2;
/** One thing in the picture, such as a ball with its blur, is within a square of this many rim widths. */
const ONE_THING = 1.6;

/** Every f x f pixels become one, from at most nine of them. */
function shrink(px, w, h, f) {
  const W = Math.floor(w / f);
  const H = Math.floor(h / f);
  const d = new Float32Array(W * H);
  const s = Math.ceil(f / 3);
  const n = Math.ceil(f / s) ** 2;
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      let sum = 0;
      for (let j = 0; j < f; j += s) for (let i = 0; i < f; i += s) sum += px[(y * f + j) * w + x * f + i];
      d[y * W + x] = sum / n;
    }
  return { d, w: W, h: H };
}

/** The value between pixels, or NaN outside. */
function value(p, x, y) {
  if (!(x >= 1 && y >= 1 && x < p.w - 2 && y < p.h - 2)) return NaN;
  const i = Math.floor(x);
  const j = Math.floor(y);
  const u = x - i;
  const v = y - j;
  const o = j * p.w + i;
  return (p.d[o] * (1 - u) + p.d[o + 1] * u) * (1 - v) + (p.d[o + p.w] * (1 - u) + p.d[o + p.w + 1] * u) * v;
}

/** How alike two looks are, whatever the light: 1 is the same. -1 when too little of it can be seen. */
function alike(a, b, part = PART) {
  let n = 0;
  let sa = 0;
  let sb = 0;
  let saa = 0;
  let sbb = 0;
  let sab = 0;
  for (let i = 0; i < a.length; i++) {
    const p = a[i];
    const q = b[i];
    if (Number.isNaN(p) || Number.isNaN(q)) continue;
    n++;
    sa += p;
    sb += q;
    saa += p * p;
    sbb += q * q;
    sab += p * q;
  }
  if (n < a.length * part) return -1;
  const va = saa - (sa * sa) / n;
  const vb = sbb - (sb * sb) / n;
  // A plain wall matches anything.
  return va > n && vb > n ? (sab - (sa * sb) / n) / Math.sqrt(va * vb) : -1;
}

/** Solves six equations. Null if they do not settle it. */
function solve(A, B) {
  const n = 6;
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < i; j++) A[i * n + j] = A[j * n + i];
    A[i * n + i] *= 1.0001;
  }
  for (let c = 0; c < n; c++) {
    let m = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(A[r * n + c]) > Math.abs(A[m * n + c])) m = r;
    if (Math.abs(A[m * n + c]) < 1e-9) return null;
    if (m !== c) {
      for (let j = 0; j < n; j++) [A[c * n + j], A[m * n + j]] = [A[m * n + j], A[c * n + j]];
      [B[c], B[m]] = [B[m], B[c]];
    }
    for (let r = c + 1; r < n; r++) {
      const q = A[r * n + c] / A[c * n + c];
      for (let j = c; j < n; j++) A[r * n + j] -= q * A[c * n + j];
      B[r] -= q * B[c];
    }
  }
  for (let c = n - 1; c >= 0; c--) {
    for (let j = c + 1; j < n; j++) B[c] -= A[c * n + j] * B[j];
    B[c] /= A[c * n + c];
  }
  return B;
}

/** The view without the square in which the brightness changes most. */
function withoutOneThing(view) {
  const n = POINTS[2];
  const cols = Math.round(2 * SIDE * n) + 1;
  const rows = Math.round((UP + DOWN) * n) + 1;
  const px = view.looks[2];
  const size = Math.round(ONE_THING * n);
  // Sums over everything above and to the left, so any square takes four of them.
  const sums = new Float64Array((cols + 1) * (rows + 1));
  for (let j = 0; j < rows; j++)
    for (let i = 0; i < cols; i++) {
      const o = j * cols + i;
      const right = i + 1 < cols ? px[o + 1] - px[o] : 0;
      const down = j + 1 < rows ? px[o + cols] - px[o] : 0;
      const change = Number.isNaN(right + down) ? 0 : right * right + down * down;
      const at = (j + 1) * (cols + 1) + i + 1;
      sums[at] = change + sums[at - 1] + sums[at - cols - 1] - sums[at - cols - 2];
    }
  let most = -1;
  let [left, top] = [0, 0];
  for (let j = 0; j + size <= rows; j++)
    for (let i = 0; i + size <= cols; i++) {
      const a = j * (cols + 1) + i;
      const b = a + size * (cols + 1);
      const sum = sums[b + size] - sums[b] - sums[a + size] + sums[a];
      if (sum > most) [most, left, top] = [sum, i, j];
    }
  const [x, y] = [left / n - SIDE, top / n - UP];
  const inside = ([u, v]) => u >= x - 1e-9 && u <= x + ONE_THING && v >= y - 1e-9 && v <= y + ONE_THING;
  return { place: view.place, looks: view.looks.map((look, l) => look.map((q, i) => (inside(SPOTS[l][i]) ? NaN : q))) };
}

export class RimFollower {
  /** `px` is the picture in which the rim was marked at `place`. */
  constructor(px, w, h, place) {
    this.w = w;
    this.h = h;
    this.f = Math.max(1, Math.floor(place.k / RIM_PX));
    const sizes = this.sizes(px);
    this.views = [this.remember(sizes, place)];
    this.view = this.views[0];
    this.place = null;
    this.speed = [0, 0];
    this.missed = 0;
    this.held = place;
    this.movedAt = -Infinity;
    this.seenAt = 0;
    /**
     * Nothing to hold on to, such as a plain wall: pushed aside, it mostly does not find the way back in the same picture.
     * Then the camera has to stand still, as it always had to. The busiest spot is left out: on a plain wall that is
     * the rim itself, which the ball covers, or the ball, which does not stay.
     */
    const rest = withoutOneThing(this.view);
    const lost = [[NUDGE, 0], [-NUDGE, 0], [0, NUDGE], [0, -NUDGE]].filter(([u, v]) => {
      const back = this.settle(sizes, rest, { ...place, x: place.x + u * place.k, y: place.y + v * place.k }, PART);
      return !back || Math.hypot(back.place.x - place.x, back.place.y - place.y) > STILL * place.k || Math.abs(back.place.k / place.k - 1) > STILL_SIZE;
    });
    this.plain = lost.length > 1;
  }

  /** The picture made small, and half that. */
  sizes(px) {
    const small = shrink(px, this.w, this.h, this.f);
    const half = shrink(small.d, small.w, small.h, 2);
    return [half, half, small];
  }

  look(sizes, level, { x, y, k, a }) {
    const s = level === 2 ? this.f : this.f * 2;
    const c = (Math.cos(a) * k) / s;
    const d = (Math.sin(a) * k) / s;
    return Float32Array.from(SPOTS[level], ([u, v]) => value(sizes[level], x / s - 0.5 + c * u - d * v, y / s - 0.5 + d * u + c * v));
  }

  remember(sizes, place) {
    return { place, looks: [0, 1, 2].map((l) => this.look(sizes, l, place)) };
  }

  /** Moves, sizes and turns the place until the view fits, a step at a time. What does not fit, such as people, counts less. */
  fit(sizes, level, view, place, steps) {
    const p = sizes[level];
    const s = level === 2 ? this.f : this.f * 2;
    const want = view.looks[level];
    const spots = SPOTS[level];
    let x = place.x / s - 0.5;
    let y = place.y / s - 0.5;
    let c = (Math.cos(place.a) * place.k) / s;
    let d = (Math.sin(place.a) * place.k) / s;
    // The light: seen = gain * remembered + lift.
    let gain = 1;
    let lift = 0;
    let n = 0;
    this.look(sizes, level, place).forEach((v, i) => {
      if (Number.isNaN(v) || Number.isNaN(want[i])) return;
      lift += v - want[i];
      n++;
    });
    if (n) lift /= n;
    let usual = 20;
    for (let step = 0; step < steps; step++) {
      const A = new Float64Array(36);
      const B = new Float64Array(6);
      const J = new Float64Array(6);
      const off = [];
      for (let i = 0; i < want.length; i++) {
        const t = want[i];
        const [qx, qy] = spots[i];
        const u = x + c * qx - d * qy;
        const v = y + d * qx + c * qy;
        const gx = value(p, u + 0.5, v) - value(p, u - 0.5, v);
        const gy = value(p, u, v + 0.5) - value(p, u, v - 0.5);
        const e = gain * t + lift - value(p, u, v);
        if (Number.isNaN(e + gx + gy)) continue;
        off.push(Math.abs(e));
        const r = e / (usual * 3);
        if (Math.abs(r) >= 1) continue;
        const weight = (1 - r * r) ** 2;
        J[0] = gx;
        J[1] = gy;
        J[2] = gx * qx + gy * qy;
        J[3] = gy * qx - gx * qy;
        J[4] = -t;
        J[5] = -1;
        for (let m = 0; m < 6; m++) {
          B[m] += weight * J[m] * e;
          for (let o = m; o < 6; o++) A[m * 6 + o] += weight * J[m] * J[o];
        }
      }
      if (off.length < want.length * PART) return null;
      off.sort((a, b) => a - b);
      // Not stricter all at once: on a plain wall the few edges are what does not fit yet, and all there is to go by.
      usual = Math.max(2, off[off.length >> 1] * 1.48, usual * 0.7);
      const by = solve(A, B);
      if (!by) return null;
      x += by[0];
      y += by[1];
      c += by[2];
      d += by[3];
      gain += by[4];
      lift += by[5];
      if (step > 1 && Math.abs(by[0]) + Math.abs(by[1]) < 0.01) break;
    }
    const out = { x: (x + 0.5) * s, y: (y + 0.5) * s, k: Math.hypot(c, d) * s, a: Math.atan2(d, c) };
    return Number.isFinite(out.x + out.y + out.k) && out.k > 0 ? out : null;
  }

  settle(sizes, view, from, part) {
    const rough = this.fit(sizes, 1, view, from, 12);
    const place = rough && this.fit(sizes, 2, view, rough, 8);
    if (!place || place.k < view.place.k * 0.4 || place.k > view.place.k * 2.5 || Math.abs(place.a) > 0.6) return null;
    // Its surroundings may still be in the picture when the rim itself is not.
    if (place.x < 0 || place.y < 0 || place.x >= this.w || place.y >= this.h) return null;
    return { place, view, match: alike(view.looks[2], this.look(sizes, 2, place), part) };
  }

  /** The best rough match within `reach` rim widths. */
  search(sizes, view, from, reach) {
    const step = from.k * 0.3;
    let best = from;
    let most = -2;
    const [left, right] = [Math.max(0, from.x - reach * from.k), Math.min(this.w, from.x + reach * from.k)];
    const [top, bottom] = [Math.max(0, from.y - reach * from.k), Math.min(this.h, from.y + reach * from.k)];
    for (let y = top; y <= bottom; y += step)
      for (let x = left; x <= right; x += step) {
        const place = { ...from, x, y };
        const m = alike(view.looks[0], this.look(sizes, 0, place));
        if (m > most) [most, best] = [m, place];
      }
    return best;
  }

  /** The next picture. Gives the place and whether the camera moves, or null when the rim cannot be seen. */
  next(t, px) {
    if (this.plain) return { ...this.held, moving: false };
    const place = this.find(t, px);
    if (place) this.seenAt = t;
    const stood = this.seenAt - this.movedAt >= CALM_S && t - this.seenAt < COVERED_S;
    return place ?? (stood ? { ...this.held, moving: false } : null);
  }

  find(t, px) {
    if (this.missed > PATIENCE && this.missed % SEARCH_EVERY) {
      this.missed++;
      return null;
    }
    const sizes = this.sizes(px);
    let best = null;
    const near = this.place && this.missed <= PATIENCE ? this.place : null;
    const attempt = (view, from) => {
      const r = this.settle(sizes, view, from, near ? PART : PART_AGAIN);
      if (r && near && (Math.hypot(r.place.x - near.x, r.place.y - near.y) > JUMP * near.k * (this.missed + 1) || Math.abs(r.place.k / near.k - 1) > GROWTH)) return;
      if (r && (!best || r.match > best.match)) best = r;
    };
    if (near) {
      const here = { ...near, x: near.x + this.speed[0], y: near.y + this.speed[1] };
      attempt(this.view, here);
      if (!best || best.match < FINE) attempt(this.view, this.search(sizes, this.view, here, 2));
      if (!best || best.match < NEW_VIEW) for (const v of this.views) if (v !== this.view) attempt(v, best && best.match > MATCH ? best.place : here);
    } else {
      for (const v of this.views) {
        // It is mostly still where it was. The search is coarse and can miss it.
        attempt(v, v.place);
        if (best && best.match > FINE) break;
        for (const z of [1, 0.85, 1.18]) attempt(v, this.search(sizes, v, { ...v.place, k: v.place.k * z }, Infinity));
        if (best && best.match > FINE) break;
      }
      if (best && best.match < MATCH_AGAIN) best = null;
    }
    if (!best || best.match < MATCH) {
      this.missed++;
      this.speed = [0, 0];
      return null;
    }
    const { place } = best;
    this.speed = this.place && !this.missed ? [place.x - this.place.x, place.y - this.place.y] : [0, 0];
    this.place = place;
    this.view = best.view;
    this.missed = 0;
    if (best.match < NEW_VIEW && best.match > CLEAR_ENOUGH && this.views.length < MOST_VIEWS) {
      this.view = this.remember(sizes, place);
      this.views.push(this.view);
    }
    // On a stand it stays exactly where the player put it.
    const h = this.held;
    if (Math.hypot(place.x - h.x, place.y - h.y) > STILL * place.k || Math.abs(place.k / h.k - 1) > STILL_SIZE || Math.abs(place.a - h.a) > STILL_TURN) {
      this.held = place;
      this.movedAt = t;
    }
    const moving = t - this.movedAt < CALM_S;
    return { ...(moving ? place : this.held), moving };
  }
}
