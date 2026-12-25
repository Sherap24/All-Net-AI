#!/usr/bin/env node
// Dev mock of the All Net AI v1 API (server/API.md). Plain Node, no deps, in-memory.
//
//   node scripts/mock-api.mjs                # http://localhost:8000
//   PORT=8001 MOCK_PLAN=free node scripts/mock-api.mjs   # free plan: trends 403, locked features
//
// Timings are shortened: preview is ready ~1.5 s after upload, analysis takes ~8 s.
// Extra dev-only endpoints: GET /__events (analytics received), POST /__reset.
import http from 'node:http';
import crypto from 'node:crypto';
import zlib from 'node:zlib';

const PORT = Number(process.env.PORT || 8000);
const PLAN = process.env.MOCK_PLAN === 'free' ? 'free' : 'pro';
const ANALYZE_MS = Number(process.env.MOCK_ANALYZE_MS || 8000);
const PREVIEW_MS = Number(process.env.MOCK_PREVIEW_MS || 1500);
/** MOCK_HISTORY=1 gives every new account three weeks of finished sessions, for looking at Today and Progress. */
const HISTORY = process.env.MOCK_HISTORY === '1';
const P = '/api/v1';

const FEATURES = ['upload_analysis', 'session_history', 'basic_insights', 'shot_review', 'form_metrics', 'trends', 'shot_clips', 'advanced_insights'];
const FREE = new Set(['upload_analysis', 'session_history', 'basic_insights', 'shot_review']);

// ---------- tiny PNG encoder (RGB) ----------
const crcTable = new Int32Array(256).map((_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c;
});
function crc32(buf) {
  let c = -1;
  for (const b of buf) c = crcTable[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ -1) >>> 0;
}
function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  const td = Buffer.concat([Buffer.from(type), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(td));
  return Buffer.concat([len, td, crc]);
}
function png(w, h, pixel) {
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) {
    raw[y * (w * 3 + 1)] = 0;
    for (let x = 0; x < w; x++) {
      const [r, g, b] = pixel(x, y);
      const o = y * (w * 3 + 1) + 1 + x * 3;
      raw[o] = r; raw[o + 1] = g; raw[o + 2] = b;
    }
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}
// A gym-ish scene at 1280x720 with a backboard and an orange rim around (800..900, 250..275).
const FRAME_W = 1280, FRAME_H = 720;
const HOOP = { x1: 790, y1: 240, x2: 910, y2: 285 };
function scene(scale) {
  return (x, y) => {
    const X = x / scale, Y = y / scale;
    if (Y > 470) return [150 + ((X / 40) | 0) % 2 * 12, 98, 52]; // wood floor
    if (X > 760 && X < 940 && Y > 110 && Y < 240) {
      // backboard
      if (X > 815 && X < 885 && Y > 170 && Y < 235 && (X < 819 || X > 881 || Y < 174 || Y > 231)) return [200, 40, 40];
      return [235, 238, 240];
    }
    if (Y >= 250 && Y <= 262 && X >= 800 && X <= 900) return [255, 110, 20]; // rim
    if (Y > 262 && Y < 330 && X > 805 && X < 895 && ((X + Y) / 9 | 0) % 2 === 0) return [220, 220, 220]; // net
    if (X > 845 && X < 855 && Y > 240 && Y < 470) return [60, 60, 66]; // pole
    // shooter silhouette
    const dx = X - 380, dy = Y - 300;
    if (dx * dx + dy * dy < 30 * 30) return [40, 40, 48];
    if (X > 350 && X < 410 && Y > 330 && Y < 470) return [40, 40, 48];
    return [44 + (Y / 18 | 0), 52 + (Y / 16 | 0), 66 + (Y / 14 | 0)]; // wall gradient
  };
}
const FRAME_PNG = png(640, 360, scene(0.5));
const THUMB_PNG = png(320, 180, scene(0.25));

// ---------- state ----------
let users = new Map(); // id -> user
let tokens = new Map(); // token -> user id
let sessions = new Map(); // id -> session (internal)
let events = [];
let reportId = 0;

const now = () => new Date().toISOString();
const uid = () => crypto.randomUUID();

function entitlements() {
  return Object.fromEntries(FEATURES.map((f) => [f, PLAN === 'pro' || FREE.has(f)]));
}
function publicUser(u) {
  return {
    id: u.id, email: u.email, display_name: u.display_name, created_at: u.created_at,
    consent_training: u.consent_training, plan: PLAN, plan_source: PLAN === 'pro' ? 'beta' : 'free',
    trial_ends_at: null, entitlements: entitlements(),
  };
}
const media = (sid, path) => `${P}/media/${sid}/${path}?t=mock-media-token`;

const BASE_SHOTS = [
  [3.4, 'made', 0.91, 'Ball dropped through the rim box cleanly.'],
  [9.8, 'missed', 0.84, 'Ball hit the rim and bounced out to the left.'],
  [15.1, 'made', 0.77, 'Ball passed through the rim box; net movement detected.'],
  [21.6, 'uncertain', 0.41, 'Ball was hidden behind the shooter near the rim.'],
  [27.0, 'missed', 0.88, 'Ball fell short of the rim.'],
  [32.9, 'made', 0.69, 'Ball entered the rim box from above.'],
  [36.2, 'uncertain', 0.35, 'Lost track of the ball after release.'],
];

function buildShots(s) {
  return BASE_SHOTS.map(([t, outcome, conf, reason], i) => ({
    shot_id: i + 1,
    release_time_s: t,
    release_frame: Math.round(t * 30),
    outcome: s.hoop ? outcome : 'uncertain',
    outcome_confidence: s.hoop ? conf : null,
    reason: s.hoop ? reason : 'Hoop was not confirmed, so made/missed could not be judged.',
    thumbnail_url: media(s.id, `shots/${i + 1}.jpg`),
    clip_url: null,
    form: PLAN === 'pro' ? { elbow_angle_deg: 88 + i * 1.7, knee_flexion_deg: 38 + i, release_height_ratio: 1.18 + i * 0.01, wrist_snap_deg: null, shooting_side: 'right', knee_bend_category: 'moderate loading', threshold_basis: 'torso_scaled', feedback_tags: ['body_drift_right'], descriptive_tags: ['strong_elbow_extension'] } : null,
  }));
}

// Days ago -> [attempts, judged, made] per session. Shaped like the design's December, ending yesterday.
const HISTORY_DAYS = {
  23: [[34, 31, 15]], 22: [[52, 47, 24]], 21: [[41, 37, 19]], 19: [[38, 35, 16]], 18: [[55, 50, 27]], 17: [[22, 20, 9]],
  15: [[48, 44, 23]], 14: [[30, 27, 13]], 13: [[26, 24, 11]], 10: [[44, 40, 19]], 9: [[44, 40, 26]], 8: [[12, 11, 5]],
  6: [[50, 46, 22]], 5: [[36, 33, 16]], 4: [[58, 53, 26]], 2: [[41, 38, 20]], 1: [[40, 36, 17]], 0: [[32, 29, 17]],
};
function seedHistory(u) {
  for (const [ago, list] of Object.entries(HISTORY_DAYS)) {
    list.forEach(([n, judged, made], k) => {
      const at = new Date();
      at.setDate(at.getDate() - Number(ago));
      at.setHours(Number(ago) === 0 ? Math.max(0, Math.min(at.getHours(), 9)) : 18, 10 + k, 0, 0);
      const shots = Array.from({ length: n }, (_, i) => {
        const outcome = i < made ? 'made' : i < judged ? 'missed' : 'uncertain';
        return { shot_id: i + 1, release_time_s: 4 + i * 9, release_frame: (4 + i * 9) * 30, outcome, outcome_confidence: 0.8, reason: 'Seeded.', thumbnail_url: null, clip_url: null, form: null };
      });
      // Spread makes through the session instead of all first.
      shots.sort((a, b) => ((a.shot_id * 7919) % n) - ((b.shot_id * 7919) % n)).forEach((x, i) => { x.shot_id = i + 1; });
      const s = {
        id: uid(), user_id: u.id, title: null, created_at: at.toISOString(), status: 'done', progress: 1, error: null,
        camera_position: 'side', orientation: 'landscape', notes: '', uploadedAt: 0, analyzeAt: null, hoop: HOOP, shots,
        corrections: new Map(), missedReports: [], retained: false, file: null, duration_s: n * 25,
      };
      sessions.set(s.id, s);
    });
  }
}

function finalShot(s, shot) {
  const c = s.corrections.get(shot.shot_id) || null;
  let final = shot.outcome;
  if (c === 'made' || c === 'missed' || c === 'not_a_shot') final = c;
  else if (c === 'cant_tell') final = 'uncertain';
  return { ...shot, correction: c, final_outcome: final };
}

function stats(s) {
  if (s.status !== 'done') return null;
  const shots = s.shots.map((x) => finalShot(s, x));
  let made = 0, missed = 0, uncertain = 0, toReview = 0;
  for (const x of shots) {
    if (x.final_outcome === 'made') made++;
    else if (x.final_outcome === 'missed') missed++;
    else if (x.final_outcome === 'uncertain') {
      uncertain++;
      if (!x.correction) toReview++;
    }
  }
  for (const m of s.missedReports) m.label === 'made' ? made++ : missed++;
  const judged = made + missed;
  return {
    attempts: made + missed + uncertain, made, missed, uncertain,
    make_pct: judged ? Math.round((made / judged) * 1000) / 10 : null,
    judged, corrected: s.corrections.size, to_review: toReview,
  };
}

/** Calendar day (YYYY-MM-DD) in an IANA zone; an unknown or missing zone means UTC. */
function dayIn(tz, date) {
  const opts = { year: 'numeric', month: '2-digit', day: '2-digit' };
  try {
    return new Intl.DateTimeFormat('en-CA', { ...opts, timeZone: tz && tz.length <= 64 ? tz : 'UTC' }).format(date);
  } catch {
    return date.toISOString().slice(0, 10);
  }
}
/**
 * Streak rules, the same as server/app/streaks.py: a session of 10+ attempts keeps the day, closing the goal keeps it
 * and banks a rest day (max 2), a missed day spends one while a streak runs, and today stays open.
 */
function streakState(done, tz, goal) {
  const g = [30, 50, 100].includes(Number(goal)) ? Number(goal) : 50;
  const total = new Map();
  const kept = new Set();
  for (const s of done) {
    const n = stats(s).attempts;
    if (!n) continue;
    const day = dayIn(tz, new Date(s.created_at));
    total.set(day, (total.get(day) || 0) + n);
    if (n >= 10 || total.get(day) >= g) kept.add(day);
  }
  const today = dayIn(tz, new Date());
  const out = { streak_days: 0, best_streak: 0, rest_days: 0, streak_kept_today: kept.has(today) };
  if (!total.size) return out;
  const next = (day) => new Date(Date.parse(day) + 864e5).toISOString().slice(0, 10);
  let bank = 0;
  for (let day = [...total.keys()].sort()[0]; day <= today; day = next(day)) {
    if (kept.has(day)) {
      out.streak_days++;
      if (total.get(day) >= g) bank = Math.min(2, bank + 1);
    } else if (day === today) {
      // still open
    } else if (out.streak_days > 0 && bank > 0) {
      bank--;
      out.streak_days++;
    } else out.streak_days = 0;
    out.best_streak = Math.max(out.best_streak, out.streak_days);
  }
  out.rest_days = bank;
  return out;
}

/** The reported shot nearest to `t`, if it is close enough to be the same shot. */
function reportAt(s, t) {
  const off = (m) => Math.round(Math.abs(m.time_s - t) * 1000) / 1000;
  const [near] = [...s.missedReports].sort((a, b) => off(a) - off(b));
  return near && off(near) <= 0.5 ? near : undefined;
}

function tick(s) {
  if (s.status === 'uploaded' && Date.now() - s.uploadedAt > PREVIEW_MS) s.status = 'preview_ready';
  if ((s.status === 'queued' || s.status === 'processing') && s.analyzeAt) {
    const f = (Date.now() - s.analyzeAt) / ANALYZE_MS;
    if (f < 0.1) { s.status = 'queued'; s.progress = 0; }
    else if (f < 1) { s.status = 'processing'; s.progress = Math.round(f * 100) / 100; }
    else { s.status = 'done'; s.progress = 1; s.shots = buildShots(s); }
  }
}

function summary(s) {
  tick(s);
  return {
    id: s.id, title: s.title, created_at: s.created_at, status: s.status,
    progress: s.status === 'done' ? 1 : s.progress, error: s.error, duration_s: 37.1,
    thumbnail_url: s.status === 'uploaded' ? null : media(s.id, 'thumb.jpg'),
    stats: stats(s),
  };
}

function detail(s) {
  const st = stats(s);
  const locked = PLAN === 'pro' ? [] : ['form_metrics', 'shot_clips', 'advanced_insights'];
  const insights = [];
  if (st) {
    if (st.make_pct != null) insights.push({ id: 'make_rate', text: `You made ${st.made} of ${st.judged} judged shots (${Math.round(st.make_pct)}%).`, metric: 'make_pct', value: st.make_pct, evidence_level: 'beta_estimate' });
    if (st.uncertain) insights.push({ id: 'uncertain', text: `${st.uncertain} shots were too hard to call. Tap them to tell us what happened.`, metric: 'uncertain', value: st.uncertain, evidence_level: 'beta_estimate' });
    if (PLAN === 'pro') insights.push({ id: 'misses_short', text: 'Most misses were short: try more leg drive on longer shots.', metric: null, value: null, evidence_level: 'beta_estimate' });
  }
  return {
    ...summary(s),
    camera_position: s.camera_position, orientation: s.orientation, notes: s.notes,
    hoop_confirmed: !!s.hoop, raw_video_retained: s.retained,
    insights,
    shots: s.status === 'done' ? s.shots.map((x) => finalShot(s, x)) : [],
    annotated_video_url: null,
    locked_features: locked,
    reported_shots: [...s.missedReports].sort((a, b) => a.time_s - b.time_s),
  };
}

// ---------- http helpers ----------
function send(res, status, body, headers = {}) {
  const h = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Headers': 'Authorization, Content-Type, Accept',
    'Access-Control-Allow-Methods': 'GET, POST, PUT, PATCH, DELETE, OPTIONS',
    ...headers,
  };
  if (body === undefined) { res.writeHead(status, h); return res.end(); }
  if (Buffer.isBuffer(body)) { res.writeHead(status, h); return res.end(body); }
  res.writeHead(status, { 'Content-Type': 'application/json', ...h });
  res.end(JSON.stringify(body));
}
const err = (res, status, detail, extra = {}) => send(res, status, { detail, ...extra });

function readBody(req) {
  return new Promise((resolve, reject) => {
    const parts = [];
    req.on('data', (c) => parts.push(c));
    req.on('end', () => resolve(Buffer.concat(parts)));
    req.on('error', reject);
  });
}
function parseMultipart(buf, contentType) {
  const m = /boundary=(?:"([^"]+)"|([^;]+))/.exec(contentType || '');
  if (!m) return { fields: {}, file: null };
  const boundary = '--' + (m[1] || m[2]);
  const fields = {};
  let file = null;
  const s = buf.toString('latin1');
  for (const part of s.split(boundary)) {
    const idx = part.indexOf('\r\n\r\n');
    if (idx < 0) continue;
    const head = part.slice(0, idx);
    const body = part.slice(idx + 4).replace(/\r\n$/, '');
    const name = /name="([^"]+)"/.exec(head)?.[1];
    const filename = /filename="([^"]*)"/.exec(head)?.[1];
    if (!name) continue;
    if (filename !== undefined) file = { name: filename, size: body.length };
    else fields[name] = Buffer.from(body, 'latin1').toString('utf8');
  }
  return { fields, file };
}

function authUser(req) {
  const m = /^Bearer (.+)$/.exec(req.headers.authorization || '');
  const id = m && tokens.get(m[1]);
  return id ? users.get(id) : null;
}

// ---------- routes ----------
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  const path = url.pathname;
  const method = req.method;
  if (method === 'OPTIONS') return send(res, 204);
  let raw;
  try {
    raw = await readBody(req);
  } catch {
    // The app cancelled the request (an aborted upload): there is nobody to answer.
    console.log(method, path, 'aborted');
    return res.destroy();
  }
  let json = null;
  if ((req.headers['content-type'] || '').includes('application/json') && raw.length) {
    try { json = JSON.parse(raw.toString('utf8')); } catch { return err(res, 400, 'Invalid JSON'); }
  }
  console.log(method, path);

  // dev-only
  if (path === '/__events') return send(res, 200, { events });
  if (path === '/__reset' && method === 'POST') { users = new Map(); tokens = new Map(); sessions = new Map(); events = []; return send(res, 204); }

  if (path === `${P}/health` || path === '/health') return send(res, 200, { ok: true });

  // media (token in query, no auth header)
  let m;
  if ((m = new RegExp(`^${P}/media/([^/]+)/(.+)$`).exec(path))) {
    if (url.searchParams.get('t') !== 'mock-media-token') return err(res, 401, 'Bad media token');
    const img = m[2] === 'preview.jpg' ? FRAME_PNG : THUMB_PNG;
    return send(res, 200, img, { 'Content-Type': 'image/png', 'Cache-Control': 'max-age=60' });
  }

  if (path === `${P}/meta/plans` && method === 'GET') {
    return send(res, 200, {
      plans: [
        { id: 'free', name: 'Free', features: FEATURES.filter((f) => FREE.has(f)) },
        { id: 'pro', name: 'Pro', features: FEATURES },
      ],
      beta_all_pro: PLAN === 'pro',
    });
  }

  if (path === `${P}/auth/signup` && method === 'POST') {
    const b = json || {};
    if (!b.email || !/^\S+@\S+\.\S+$/.test(b.email)) return err(res, 422, 'Enter a valid email.');
    if (!b.password || b.password.length < 8) return err(res, 422, 'Password must be at least 8 characters.');
    if (new Date().getUTCFullYear() - Number(b.birth_year) < 13) return err(res, 422, 'You must be 13 or older to join the beta.');
    if (b.consent_analysis !== true) return err(res, 422, 'Consent to analyze your videos is required.');
    for (const u of users.values()) if (u.email.toLowerCase() === b.email.toLowerCase()) return err(res, 409, 'An account with this email already exists.');
    const u = { id: uid(), email: b.email, password: b.password, display_name: b.display_name || 'Hooper', created_at: now(), consent_training: !!b.consent_training };
    users.set(u.id, u);
    if (HISTORY) seedHistory(u);
    const token = 'tok_' + uid();
    tokens.set(token, u.id);
    return send(res, 201, { token, user: publicUser(u) });
  }
  if (path === `${P}/auth/login` && method === 'POST') {
    const b = json || {};
    for (const u of users.values()) {
      if (u.email.toLowerCase() === String(b.email || '').toLowerCase() && u.password === b.password) {
        const token = 'tok_' + uid();
        tokens.set(token, u.id);
        return send(res, 200, { token, user: publicUser(u) });
      }
    }
    return err(res, 401, 'Invalid email or password.');
  }

  const user = authUser(req);
  if (!user) return err(res, 401, 'Not authenticated');
  const mine = () => [...sessions.values()].filter((s) => s.user_id === user.id);

  if (path === `${P}/me`) {
    if (method === 'GET') return send(res, 200, publicUser(user));
    if (method === 'PATCH') {
      const b = json || {};
      if (typeof b.display_name === 'string') user.display_name = b.display_name;
      if (typeof b.consent_training === 'boolean') user.consent_training = b.consent_training;
      return send(res, 200, publicUser(user));
    }
    if (method === 'DELETE') {
      users.delete(user.id);
      for (const [t, id] of tokens) if (id === user.id) tokens.delete(t);
      for (const s of mine()) sessions.delete(s.id);
      return send(res, 204);
    }
  }
  if (path === `${P}/me/summary` && method === 'GET') {
    const done = mine().map((s) => (tick(s), s)).filter((s) => s.status === 'done');
    const t = done.reduce((a, s) => { const st = stats(s); a.attempts += st.attempts; a.made += st.made; a.missed += st.missed; return a; }, { attempts: 0, made: 0, missed: 0 });
    const j = t.made + t.missed;
    return send(res, 200, { sessions: done.length, ...t, make_pct: j ? Math.round((t.made / j) * 1000) / 10 : null, ...streakState(done, url.searchParams.get('tz'), url.searchParams.get('goal')) });
  }
  if (path === `${P}/events` && method === 'POST') {
    events.push({ user_id: user.id, ...(json || {}), at: now() });
    return send(res, 204);
  }
  if (path === `${P}/trends` && method === 'GET') {
    if (PLAN !== 'pro') return err(res, 403, 'Trends are a Pro feature.', { code: 'pro_required', feature: 'trends' });
    const done = mine().map((s) => (tick(s), s)).filter((s) => s.status === 'done');
    const points = done.map((s) => { const st = stats(s); return { session_id: s.id, date: s.created_at, attempts: st.attempts, made: st.made, missed: st.missed, make_pct: st.make_pct }; });
    const t = points.reduce((a, p) => { a.attempts += p.attempts; a.made += p.made; a.missed += p.missed; return a; }, { attempts: 0, made: 0, missed: 0 });
    const j = t.made + t.missed;
    return send(res, 200, { points, totals: { sessions: points.length, ...t, make_pct: j ? Math.round((t.made / j) * 1000) / 10 : null } });
  }

  if (path === `${P}/sessions`) {
    if (method === 'GET') {
      const list = mine().sort((a, b) => b.created_at.localeCompare(a.created_at)).map(summary);
      return send(res, 200, { sessions: list });
    }
    if (method === 'POST') {
      const { fields, file } = parseMultipart(raw, req.headers['content-type']);
      if (!file) return err(res, 422, 'A video file is required.');
      const s = {
        id: uid(), user_id: user.id, title: fields.title || null, created_at: now(), status: 'uploaded', progress: 0, error: null,
        camera_position: fields.camera_position || null, orientation: fields.orientation || null, notes: fields.notes || '',
        uploadedAt: Date.now(), analyzeAt: null, hoop: null, shots: [], corrections: new Map(), missedReports: [],
        retained: user.consent_training, file,
      };
      sessions.set(s.id, s);
      return send(res, 201, detail(s));
    }
  }

  if ((m = new RegExp(`^${P}/sessions/([^/]+)(/.*)?$`).exec(path))) {
    const s = sessions.get(m[1]);
    if (!s || s.user_id !== user.id) return err(res, 404, 'Session not found');
    tick(s);
    const sub = m[2] || '';
    if (sub === '' && method === 'GET') return send(res, 200, detail(s));
    if (sub === '' && method === 'DELETE') { sessions.delete(s.id); return send(res, 204); }
    if (sub === '/preview' && method === 'GET') {
      if (s.status === 'uploaded') return err(res, 409, 'Preview not ready yet');
      return send(res, 200, { frame_url: media(s.id, 'preview.jpg'), frame_w: FRAME_W, frame_h: FRAME_H, fps: 30.0, duration_s: 37.1, proposed_hoop: HOOP, proposal_reason: 'Found an orange ring under a backboard (confidence 0.82).' });
    }
    if (sub === '/analyze' && method === 'POST') {
      if (s.status !== 'preview_ready') return err(res, 409, `Session is ${s.status}`);
      const h = json?.hoop ?? null;
      if (h) {
        const ok = ['x1', 'y1', 'x2', 'y2'].every((k) => typeof h[k] === 'number') && h.x2 > h.x1 && h.y2 > h.y1 && h.x1 >= 0 && h.y1 >= 0 && h.x2 <= FRAME_W && h.y2 <= FRAME_H;
        if (!ok) return err(res, 422, 'Hoop box must be inside the frame with x2 > x1 and y2 > y1.');
        if (h.x2 - h.x1 < 10 || h.y2 - h.y1 < 5) return err(res, 422, 'Hoop box is too small.');
      }
      s.hoop = h;
      s.status = 'queued';
      s.analyzeAt = Date.now();
      return send(res, 202, detail(s));
    }
    let sm;
    if ((sm = /^\/shots\/(\d+)\/correction$/.exec(sub))) {
      const shot = s.shots.find((x) => x.shot_id === Number(sm[1]));
      if (!shot) return err(res, 404, 'Shot not found');
      if (method === 'PUT') {
        const label = json?.label;
        if (!['made', 'missed', 'not_a_shot', 'cant_tell'].includes(label)) return err(res, 422, 'Invalid label');
        s.corrections.set(shot.shot_id, label);
        return send(res, 200, finalShot(s, shot));
      }
      if (method === 'DELETE') { s.corrections.delete(shot.shot_id); return send(res, 204); }
    }
    if (sub === '/missed-shot' && method === 'POST') {
      const t = Number(json?.time_s);
      if (!isFinite(t) || t < 0 || !['made', 'missed'].includes(json?.label)) return err(res, 422, 'time_s and label (made|missed) are required.');
      if (s.status !== 'done') return err(res, 409, 'The analysis is not finished yet.');
      let r = reportAt(s, t);
      if (r) r.label = json.label;
      else s.missedReports.push((r = { id: ++reportId, time_s: t, label: json.label, created_at: now() }));
      return send(res, 201, { id: r.id, time_s: r.time_s, label: r.label, is_attempt: 1 });
    }
    if (sub === '/missed-shot' && method === 'DELETE') {
      const q = url.searchParams.get('time_s');
      if (!q || !isFinite(Number(q))) return err(res, 422, 'time_s must be a number.');
      const r = reportAt(s, Number(q));
      s.missedReports = s.missedReports.filter((x) => x !== r);
      return send(res, 204);
    }
  }
  return err(res, 404, 'Not found');
});

server.listen(PORT, () => console.log(`mock All Net AI API on http://localhost:${PORT}${P} (plan=${PLAN})`));
