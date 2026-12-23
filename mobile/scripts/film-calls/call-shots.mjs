// Runs the Android app's shot search and make/miss calls on a video file on a computer.
//   node call-shots.mjs <model.onnx> <video> <rim x> <rim y> <rim r> [balls.json]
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
import { COLS, RimScan, ROWS, SCAN_FPS, scanArea } from '../../src/film/scan.ts';

const ort = createRequire(join(resolve(process.env.ORT_NODE ?? '.'), 'x.js'))('onnxruntime-node');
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

/** Calls `look(pixels, time)` for each picture, one at a time. */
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
      look(buf, t);
    }
  }
}

// 1. The search, as in AreaReader.kt: 4 x 4 brightness samples a cell.
const area = scanArea(rim, w / h);
const N = 4;
const places = [];
for (let c = 0; c < ROWS * COLS; c++)
  for (let k = 0; k < N * N; k++) {
    const u = area.x + (area.w * ((c % COLS) + ((k % N) + 0.5) / N)) / COLS;
    const v = area.y + (area.h * (Math.floor(c / COLS) + (Math.floor(k / N) + 0.5) / N)) / ROWS;
    places.push(u < 0 || u >= 1 || v < 0 || v >= 1 ? -1 : Math.floor(v * h) * w + Math.floor(u * w));
  }
const scan = new RimScan();
let due = -Infinity;
await read('format=yuv420p,extractplanes=y', w * h, 0, Infinity, (px, t) => {
  if (t < due) return;
  due = t + 0.75 / SCAN_FPS;
  const grid = new Uint8Array(COLS * ROWS);
  for (let c = 0; c < grid.length; c++) {
    let sum = 0;
    let n = 0;
    for (let k = c * N * N; k < (c + 1) * N * N; k++) if (places[k] >= 0) (sum += px[places[k]]), n++;
    grid[c] = n ? Math.floor(sum / n) : 0;
  }
  scan.push(t, grid);
});
const marks = scan.end();

// 2. The calls, as in BallFinder.kt.
const session = await ort.InferenceSession.create(model, { intraOpNumThreads: Number(process.env.THREADS ?? 0) });
const see = lookArea(rim, w / h);
const MEAN = [0.485, 0.456, 0.406];
const STD = [0.229, 0.224, 0.225];
const blank = () => new Float32Array(3 * SIDE * SIDE);
/** The area as TILE x TILE pixels, 0 to 255. NaN outside the picture. */
const n = Math.min(4, Math.max(1, Math.ceil((see.w * w) / TILE - 0.25)));
function cut(px) {
  const out = new Float32Array(TILE * TILE * 3).fill(NaN);
  for (let j = 0; j < TILE; j++)
    for (let i = 0; i < TILE; i++)
      for (let c = 0; c < 3; c++) {
        let sum = 0;
        let count = 0;
        for (let k = 0; k < n * n; k++) {
          const u = see.x + (see.w * (i + ((k % n) + 0.5) / n)) / TILE;
          const v = see.y + (see.h * (j + (Math.floor(k / n) + 0.5) / n)) / TILE;
          if (u < 0 || u >= 1 || v < 0 || v >= 1) continue;
          const [fx, fy] = [Math.max(0, u * w - 0.5), Math.max(0, v * h - 0.5)];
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

const round = (n) => Math.round(n * 1000) / 1000;
const shots = [];
const seen = [];
for (const markS of marks) {
  const { from, to } = lookWindow(markS);
  const at = [];
  const tiles = [];
  let next = -Infinity;
  await read('format=rgb24', w * h * 3, from, to, (px, t) => {
    if (t < next) return;
    next = t + 0.75 / LOOK_FPS;
    tiles.push(cut(px));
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
  shots.push({ markS: round(markS), seenS: round(markS - 0.4), call: v.call ?? 'unsure', why: v.why });
  seen.push({ markS, looks: toLooks(at, all) });
}
if (rest[3]) writeFileSync(rest[3], JSON.stringify(seen));
console.log(JSON.stringify({ video, width: w, height: h, rim, detectorRuns: runs, shots }, null, 1));
