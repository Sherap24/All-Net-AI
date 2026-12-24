// Runs the Android app's shot search and make/miss calls on a video file on a computer.
//   node call-shots.mjs <model.onnx> <video> <rim x> <rim y> <rim r> [balls.json]
// RIM_AT is the second of the video in which the rim is there, 0 if left out. FINDS=1 stops before the calls.
// The rim is in fractions of the picture as shown (after rotation): x and y are its centre, from the left and
// top; r is HALF the rim's width divided by the picture's width. balls.json gets what the detector sees
// in every moment, also those the app would not need to look at.
// The rules are the app's own (src/film). The video reading is redone here with ffmpeg, following
// modules/rim-scan. Needs ffmpeg and onnxruntime-node (ORT_NODE: folder that has it in node_modules).
import { execFileSync, spawn } from 'node:child_process';
import { writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';
import { ACROSS, callShot, LOOK_FPS, lookArea, lookWindow, MIN_SCORE, SIDE, TILE, toLooks } from '../../src/film/look.ts';
import { clampRim } from '../../src/film/model.ts';
import { COLS, RimScan, ROWS, SCAN_FPS, scanArea, seenAt } from '../../src/film/scan.ts';
import { RimFollower } from './follow-rim.mjs';

const ort = !process.env.FINDS && createRequire(join(resolve(process.env.ORT_NODE ?? '.'), 'x.js'))('onnxruntime-node');
const [model, video, ...rest] = process.argv.slice(2);
const [x, y, r] = rest.slice(0, 3).map(Number);
if (![x, y, r].every(Number.isFinite)) {
  console.error('node call-shots.mjs <model.onnx> <video> <rim x> <rim y> <rim r> [balls.json]');
  process.exit(2);
}

const probe = (...a) => JSON.parse(execFileSync('ffprobe', ['-v', 'error', '-select_streams', 'v:0', ...a, '-of', 'json', video], { maxBuffer: 1 << 30 }));
const s = probe('-show_streams').streams[0];
const turn = Math.abs(s.side_data_list?.find((d) => d.rotation !== undefined)?.rotation ?? 0) % 180;
const [w, h] = turn === 90 ? [s.height, s.width] : [s.width, s.height];
const times = probe('-show_entries', 'packet=pts_time').packets.map((p) => Number(p.pts_time)).sort((a, b) => a - b);
const rim = clampRim({ x, y, r });

/** Calls `look(pixels, time)` for each picture, one at a time, until it says false. */
async function read(filter, bytes, from, to, look) {
  const first = times.findIndex((t) => t >= from - 1e-4);
  const seek = first > 0 ? ['-ss', String(Math.max(0, times[first] - 0.002))] : [];
  // 'fatal': it complains about pictures with equal times, which are fine, and about being stopped early.
  const ff = spawn('ffmpeg', ['-v', 'fatal', ...seek, '-i', video, '-map', '0:v:0', '-vf', filter, '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], { stdio: ['ignore', 'pipe', 'inherit'] });
  const buf = Buffer.alloc(bytes);
  let have = 0;
  let n = Math.max(0, first);
  for await (const chunk of ff.stdout) {
    for (let at = 0; at < chunk.length; ) {
      const k = Math.min(bytes - have, chunk.length - at);
      chunk.copy(buf, have, at, at + k);
      have += k;
      at += k;
      if (have < bytes) continue;
      have = 0;
      const t = times[n++];
      if (t === undefined || t > to) return void ff.kill();
      if (look(buf, t) === false) return void ff.kill();
    }
  }
}

const LUMA = 'format=yuv420p,extractplanes=y';
const marked = { x: rim.x * w, y: rim.y * h, k: 2 * rim.r * w, a: 0 };
/** A follower that knows the rim from the picture at this time, where it is at `place`. */
async function follower(at, place) {
  let made = null;
  let best = Infinity;
  await read(LUMA, w * h, Math.max(0, at - 0.1), Infinity, (px, t) => {
    if (Math.abs(t - at) < best) made = Buffer.from(px);
    best = Math.min(best, Math.abs(t - at));
    return t < at;
  });
  return new RimFollower(made, w, h, place);
}
/** Where a point is, given as fractions of an area that was made for the rim at `from`. */
function onPicture(area, from, place, u, v) {
  const x = ((area.x + area.w * u) * w - from.x) / from.k;
  const y = ((area.y + area.h * v) * h - from.y) / from.k;
  const [c, d] = [Math.cos(place.a) * place.k, Math.sin(place.a) * place.k];
  return [place.x + c * x - d * y, place.y + d * x + c * y];
}

// 1. The search, as in AreaReader.kt: 4 x 4 brightness samples a cell.
const area = scanArea(rim, w / h);
const N = 4;
let places = [];
let placesFor = null;
function findPlaces(place) {
  if (placesFor && ['x', 'y', 'k', 'a'].every((i) => placesFor[i] === place[i])) return;
  placesFor = place;
  places = [];
  for (let c = 0; c < ROWS * COLS; c++)
    for (let k = 0; k < N * N; k++) {
      const [x, y] = onPicture(area, marked, place, ((c % COLS) + ((k % N) + 0.5) / N) / COLS, (Math.floor(c / COLS) + (Math.floor(k / N) + 0.5) / N) / ROWS);
      places.push(x < 0 || x >= w || y < 0 || y >= h ? -1 : Math.floor(y) * w + Math.floor(x));
    }
}
const scan = new RimScan();
const follow = await follower(Number(process.env.RIM_AT ?? 0), marked);
/** Where the rim was at each time. */
const path = [];
let due = -Infinity;
await read(LUMA, w * h, 0, Infinity, (px, t) => {
  if (t < due) return;
  due = t + 0.75 / SCAN_FPS;
  const place = follow.next(t, px);
  path.push({ t, place });
  if (!place) return;
  findPlaces(place);
  const grid = new Uint8Array(COLS * ROWS);
  for (let c = 0; c < grid.length; c++) {
    let sum = 0;
    let n = 0;
    for (let k = c * N * N; k < (c + 1) * N * N; k++) if (places[k] >= 0) (sum += px[places[k]]), n++;
    grid[c] = n >= (place.moving ? N * N : 1) ? Math.max(1, Math.floor(sum / n)) : 0;
  }
  scan.push(t, grid, place.moving);
});
const marks = scan.end();
/** The last place the rim was seen at or before a time. */
const placeAt = (t) => path.findLast((p) => p.place && p.t <= t + 1e-3)?.place ?? marked;
const round = (n) => Math.round(n * 1000) / 1000;
if (process.env.PATH_JSON) writeFileSync(process.env.PATH_JSON, JSON.stringify(path));
if (process.env.FINDS) {
  console.log(JSON.stringify({ video, width: w, height: h, rim, unseen: path.filter((p) => !p.place).length / path.length, shots: marks.map((m) => ({ markS: round(m), seenS: round(seenAt(m)) })) }, null, 1));
  process.exit(0);
}

// 2. The calls, as in BallFinder.kt.
const session = await ort.InferenceSession.create(model, { intraOpNumThreads: Number(process.env.THREADS ?? 0) });
const MEAN = [0.485, 0.456, 0.406];
const STD = [0.229, 0.224, 0.225];
const blank = () => new Float32Array(3 * SIDE * SIDE);
/** The area as TILE x TILE pixels, 0 to 255. NaN outside the picture. */
function cut(px, see, from, place) {
  const n = Math.min(4, Math.max(1, Math.ceil((see.w * w) / TILE - 0.25)));
  const out = new Float32Array(TILE * TILE * 3).fill(NaN);
  for (let j = 0; j < TILE; j++)
    for (let i = 0; i < TILE; i++)
      for (let c = 0; c < 3; c++) {
        let sum = 0;
        let count = 0;
        for (let k = 0; k < n * n; k++) {
          const [x, y] = onPicture(see, from, place, (i + ((k % n) + 0.5) / n) / TILE, (j + (Math.floor(k / n) + 0.5) / n) / TILE);
          if (x < 0 || x >= w || y < 0 || y >= h) continue;
          const [fx, fy] = [Math.max(0, x - 0.5), Math.max(0, y - 0.5)];
          const [x0, y0] = [Math.floor(fx), Math.floor(fy)];
          const [x1, y1] = [Math.min(w - 1, x0 + 1), Math.min(h - 1, y0 + 1)];
          const p = (yy, xx) => px[(yy * w + xx) * 3 + c];
          sum += (p(y0, x0) * (1 - fx + x0) + p(y0, x1) * (fx - x0)) * (1 - fy + y0) + (p(y1, x0) * (1 - fx + x0) + p(y1, x1) * (fx - x0)) * (fy - y0);
          count++;
        }
        if (count) out[(j * TILE + i) * 3 + c] = sum / count;
      }
  return out;
}
function lay(sheet, slot, rgb) {
  const left = (slot % ACROSS) * TILE;
  const top = Math.floor(slot / ACROSS) * TILE;
  for (let i = 0; i < TILE * TILE * 3; i++) {
    const c = i % 3;
    const at = Math.floor(i / 3);
    if (!Number.isNaN(rgb[i])) sheet[c * SIDE * SIDE + (top + Math.floor(at / TILE)) * SIDE + left + (at % TILE)] = (rgb[i] / 255 - MEAN[c]) / STD[c];
  }
}
let runs = 0;
async function detect(sheet, moments, out) {
  runs++;
  const res = await session.run({ [session.inputNames[0]]: new ort.Tensor('float32', sheet, [1, 3, SIDE, SIDE]) });
  const { dets, labels } = res;
  const per = labels.dims[2];
  const found = [];
  for (let q = 0; q < dets.dims[1]; q++) {
    const score = 1 / (1 + Math.exp(-labels.data[q * per]));
    if (score < MIN_SCORE) continue;
    const [cx, cy, bw, bh] = dets.data.subarray(q * 4, q * 4 + 4);
    const col = Math.floor((cx * SIDE) / TILE);
    const row = Math.floor((cy * SIDE) / TILE);
    const slot = row * ACROSS + col;
    if (col >= ACROSS || slot >= moments.length) continue;
    found.push([moments[slot], (cx * SIDE) / TILE - col, (cy * SIDE) / TILE - row, (bw * SIDE) / TILE, (bh * SIDE) / TILE, score]);
  }
  found.sort((a, b) => b[5] - a[5]);
  const kept = [];
  for (const f of found) if (!kept.some((k) => k[0] === f[0] && overlap(k, f) > 0.5)) kept.push(f);
  for (const k of kept) out.push(...k);
}
function overlap(a, b) {
  const side = (i, j) => Math.max(0, Math.min(a[i] + a[j] / 2, b[i] + b[j] / 2) - Math.max(a[i] - a[j] / 2, b[i] - b[j] / 2));
  const both = side(1, 3) * side(2, 4);
  return both / (a[3] * a[4] + b[3] * b[4] - both);
}

const shots = [];
const seen = [];
for (const markS of marks) {
  const { from, to } = lookWindow(markS);
  const at = [];
  const tiles = [];
  let next = -Infinity;
  // As in callShots.ts: followed from where the rim was when the ball came, or if the camera has not moved, from the start.
  const last = placeAt(seenAt(markS));
  const moved = Math.hypot(last.x - marked.x, last.y - marked.y) > 1e-3 || Math.abs(last.k - marked.k) > 1e-3;
  const there = moved ? { ...last, a: 0 } : marked;
  const see = lookArea({ x: there.x / w, y: there.y / h, r: there.k / w / 2 }, w / h);
  const shotFollow = await follower(moved ? seenAt(markS) : Number(process.env.RIM_AT ?? 0), there);
  await read('format=rgb24', w * h * 3, from, to, (px, t) => {
    if (t < next) return;
    next = t + 0.75 / LOOK_FPS;
    const luma = Buffer.alloc(w * h);
    for (let i = 0; i < luma.length; i++) luma[i] = 0.2126 * px[i * 3] + 0.7152 * px[i * 3 + 1] + 0.0722 * px[i * 3 + 2];
    const place = shotFollow.next(t, luma);
    if (!place) return;
    tiles.push(cut(px, see, there, place));
    at.push(t);
  });
  const all = [];
  const looked = new Set();
  const reader = {
    times: at,
    async find(moments) {
      for (const m of moments) looked.add(m);
      const balls = [];
      for (let k = 0; k < moments.length; k += ACROSS * ACROSS) {
        const some = moments.slice(k, k + ACROSS * ACROSS);
        const sheet = blank();
        some.forEach((m, slot) => lay(sheet, slot, tiles[m]));
        await detect(sheet, some, balls);
      }
      all.push(...balls);
      return balls;
    },
  };
  const v = await callShot(reader);
  if (rest[3]) await reader.find(at.map((_, i) => i).filter((i) => !looked.has(i)));
  shots.push({ markS: round(markS), seenS: round(seenAt(markS)), call: v.call ?? 'unsure', why: v.why });
  seen.push({ markS, looks: toLooks(at, all) });
}
if (rest[3]) writeFileSync(rest[3], JSON.stringify(seen));
console.log(JSON.stringify({ video, width: w, height: h, rim, detectorRuns: runs, shots }, null, 1));
