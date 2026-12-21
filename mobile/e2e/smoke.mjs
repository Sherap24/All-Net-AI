#!/usr/bin/env node
// Playwright smoke test of the web build. Runs against the mock API or the real backend.
//
//   APP_URL=http://localhost:8081 API_URL=http://localhost:8000 node e2e/smoke.mjs
//
// APP_URL: where the web export is served (built with EXPO_PUBLIC_API_URL pointing at the API,
//          or `same-origin` when the backend serves the export itself: APP_URL=API_URL).
// API_URL: the API origin. MOCK=1/0 forces mock/real mode; by default the mock is detected by
//          its dev-only GET /__events endpoint (JSON). The mock's canned data is not assumed
//          against the real backend: the hoop box is drawn on the real preview (HOOP=x1,y1,x2,y2
//          in frame pixels, else the server's proposal), and outcomes may all be uncertain.
// VIDEO: path to a video to upload (default: a tiny generated placeholder file; fine for the mock,
//        use a real clip against the real backend). SHOTS_DIR: screenshot folder.
// ANALYZE_TIMEOUT_MS: how long to wait for analysis (default 60 s; raise it for the real backend).
// SCALE: deviceScaleFactor for screenshots (default 2).
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const APP_URL = (process.env.APP_URL || 'http://localhost:8081').replace(/\/$/, '');
const API_URL = (process.env.API_URL || 'http://localhost:8000').replace(/\/$/, '');
const SHOTS = process.env.SHOTS_DIR || '/tmp/mobile-shots';
const ANALYZE_TIMEOUT = Number(process.env.ANALYZE_TIMEOUT_MS || 60000);
const WIDTH = Number(process.env.WIDTH || 390);
const HEIGHT = Number(process.env.HEIGHT || 844);
const SCALE = Number(process.env.SCALE || 2);
const HOOP_ENV = (process.env.HOOP || '').split(',').map(Number).filter((n) => Number.isFinite(n));
fs.mkdirSync(SHOTS, { recursive: true });

let video = process.env.VIDEO;
if (!video) {
  video = path.join(os.tmpdir(), 'allnet-smoke.mp4');
  fs.writeFileSync(video, Buffer.alloc(256 * 1024, 7)); // placeholder bytes, enough to see progress
}

const tid = (id) => `[data-testid="${id}"]`;
let step = 0;
const errors = [];

async function shot(page, name, fullPage = true) {
  step++;
  const file = path.join(SHOTS, `${String(step).padStart(2, '0')}-${name}.png`);
  await page.screenshot({ path: file, fullPage });
  console.log('  screenshot', file);
}

async function detectMock() {
  if (process.env.MOCK === '1') return true;
  if (process.env.MOCK === '0') return false;
  try {
    const r = await fetch(`${API_URL}/__events`);
    const ct = r.headers.get('content-type') || '';
    return r.ok && ct.includes('json') && Array.isArray((await r.json()).events);
  } catch {
    return false;
  }
}

/** Drag a box on the hoop canvas. `box` is in frame pixels, or fractions of the canvas with `frac`. */
async function dragBox(page, frame, box, frac = false) {
  const c = await page.locator(tid('hoop-canvas')).boundingBox();
  if (!c) throw new Error('no hoop canvas');
  const sx = frac ? c.width : c.width / frame.w;
  const sy = frac ? c.height : c.height / frame.h;
  const x0 = c.x + box.x1 * sx;
  const y0 = c.y + box.y1 * sy;
  const x1 = c.x + box.x2 * sx;
  const y1 = c.y + box.y2 * sy;
  await page.mouse.move(x0, y0);
  await page.mouse.down();
  await page.mouse.move(x1, y1, { steps: 8 });
  await page.mouse.up();
}

let currentPage = null;
async function main() {
  const MOCK = await detectMock();
  console.log(`mode: ${MOCK ? 'mock API' : 'real backend'} (${API_URL}), viewport ${WIDTH}x${HEIGHT} @${SCALE}x`);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: WIDTH, height: HEIGHT }, deviceScaleFactor: SCALE });
  const page = await ctx.newPage();
  currentPage = page;
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text()}`);
  });
  page.on('dialog', (d) => d.accept());
  page.on('response', (r) => {
    if (r.status() >= 500) errors.push(`HTTP ${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  page.setDefaultTimeout(15000);

  console.log('1. welcome');
  await page.goto(APP_URL);
  await page.waitForSelector(tid('screen-welcome'));
  await shot(page, 'welcome');

  console.log('2. privacy');
  await page.click(tid('welcome-privacy'));
  await page.waitForSelector(tid('screen-privacy'));
  await shot(page, 'privacy');
  await page.goBack();
  await page.waitForSelector(tid('welcome-signup'));

  console.log('3. signup (under-13 rejected, then success)');
  await page.click(tid('welcome-signup'));
  await page.waitForSelector(tid('screen-signup'));
  const email = `smoke+${Date.now()}@example.com`;
  await page.fill(tid('signup-email'), email);
  await page.fill(tid('signup-password'), 'hoops-12345');
  await page.fill(tid('signup-name'), 'Smoke Tester');
  await page.fill(tid('signup-birth-year'), String(new Date().getFullYear() - 10));
  await page.click(tid('signup-consent-analysis'));
  await page.click(tid('signup-submit'));
  await page.waitForSelector(`${tid('signup-error')} >> text=13 or older`);
  await shot(page, 'signup-under13');
  await page.fill(tid('signup-birth-year'), '2001');
  await page.click(tid('signup-submit'));
  await page.waitForSelector(tid('screen-home'));
  await page.waitForSelector(tid('home-empty'));
  await shot(page, 'home-empty');

  console.log('4. new session + upload');
  await page.click(tid('tab-new'));
  await page.waitForSelector(tid('screen-new'));
  await shot(page, 'new-session');
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click(tid('new-pick'))]);
  await chooser.setFiles(video);
  await page.waitForSelector(tid('new-selected'));
  await page.fill(tid('new-title'), 'Smoke shootaround');
  await page.click(tid('new-camera-side'));
  await page.click(tid('new-orientation-landscape'));
  await shot(page, 'new-session-selected');
  const previewResp = page.waitForResponse(
    (r) => /\/sessions\/[^/]+\/preview$/.test(new URL(r.url()).pathname) && r.status() === 200,
    { timeout: 120000 },
  );
  await page.click(tid('new-upload'));

  console.log('5. hoop confirm');
  await page.waitForSelector(tid('screen-hoop'));
  const preview = await (await previewResp).json();
  const frame = { w: preview.frame_w, h: preview.frame_h };
  console.log(`  preview ${frame.w}x${frame.h}, proposed hoop: ${JSON.stringify(preview.proposed_hoop)}`);
  await page.waitForSelector(tid('hoop-canvas'), { timeout: 60000 });
  // The real preview frame must have loaded (not just the box).
  await page.waitForFunction(
    (sel) => [...document.querySelectorAll(`${sel} img`)].some((i) => i.complete && i.naturalWidth > 0),
    tid('hoop-frame'),
    { timeout: 30000 },
  );
  if (preview.proposed_hoop) await page.waitForSelector(tid('hoop-box'));
  await page.waitForTimeout(500);
  await shot(page, 'hoop-proposed');
  // Draw a new box by dragging on the frame. Mock: anywhere. Real: on the rim, so the
  // analysis is meaningful (HOOP env, else the server's proposal).
  if (MOCK) {
    await dragBox(page, frame, { x1: 0.6, y1: 0.32, x2: 0.72, y2: 0.4 }, true);
  } else {
    const target = HOOP_ENV.length === 4
      ? { x1: HOOP_ENV[0], y1: HOOP_ENV[1], x2: HOOP_ENV[2], y2: HOOP_ENV[3] }
      : preview.proposed_hoop;
    if (!target) throw new Error('No hoop proposal for this clip: pass HOOP=x1,y1,x2,y2 (frame pixels).');
    await dragBox(page, frame, target);
  }
  await page.waitForSelector(tid('hoop-box'));
  if (preview.proposed_hoop) await page.waitForSelector(tid('hoop-reset'));
  await shot(page, 'hoop-drawn');
  await page.click(tid('hoop-confirm'));

  console.log('6. processing');
  await page.waitForSelector(tid('screen-processing'));
  // Wait for real progress (or the finished session, if analysis outran the poll).
  await Promise.race([
    page.waitForSelector(`${tid('processing-pct')} >> text=/[1-9]\\d*%/`, { timeout: ANALYZE_TIMEOUT }),
    page.waitForSelector(tid('session-stats'), { timeout: ANALYZE_TIMEOUT }),
  ]);
  if (await page.locator(tid('screen-processing')).count()) await shot(page, 'processing');

  console.log('7. session detail');
  await page.waitForSelector(tid('session-stats'), { timeout: ANALYZE_TIMEOUT });
  await page.waitForSelector(tid('shot-list'));
  await shot(page, 'session-detail');

  console.log('8. correct a shot');
  const rows = page.locator('[data-testid^="shot-row-"]');
  const count = await rows.count();
  if (!count) throw new Error('no shots');
  const firstId = (await rows.first().getAttribute('data-testid')).replace('shot-row-', '');
  await rows.first().click();
  await page.waitForSelector(tid('shot-sheet'));
  if (!MOCK) {
    // A real clip must load and be playable in the sheet (Pro during the beta).
    await page.waitForFunction(
      (sel) => [...document.querySelectorAll(`${sel} video`)].some((v) => v.readyState >= 2 && v.videoWidth > 0),
      tid('shot-clip'),
      { timeout: 30000 },
    );
    await page.waitForTimeout(800);
  }
  await shot(page, 'shot-sheet', false);
  await page.click(tid('correct-not_a_shot'));
  await page.waitForSelector(tid('correct-undo'));
  await shot(page, 'shot-sheet-corrected', false);
  await page.click(tid('shot-sheet-close'));
  await page.waitForSelector(tid(`shot-corrected-${firstId}`));

  console.log('9. report a missed shot');
  await page.click(tid('missed-open'));
  // Inside the clip: the mock reports 37 s, the demo clip is 14 s.
  const missedAt = Math.max(1, Math.floor((preview.duration_s || 13) * 0.8));
  await page.fill(tid('missed-time'), `0:${String(missedAt).padStart(2, '0')}`);
  await page.click(tid('missed-label-made'));
  await page.click(tid('missed-submit'));
  await page.waitForSelector(tid('toast'));
  await shot(page, 'session-after-corrections');
  if (await page.locator(tid('session-review-cta')).count()) {
    // Quick review shows a plain-language reason, never the pipeline's raw text.
    await page.click(tid('session-review-cta'));
    await page.waitForSelector(tid('review-reason'));
    const why = await page.locator(tid('review-reason')).innerText();
    if (/uncertain:|insufficient/i.test(why)) throw new Error(`raw reason leaked: ${why}`);
    await shot(page, 'quick-review');
    await page.click(tid('review-close'));
    await page.waitForSelector(tid('session-stats'));
  }

  console.log('10. share');
  await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: APP_URL }).catch(() => {});
  await page.click(tid('session-share'));
  await page.waitForTimeout(500);

  console.log('11. home feed (full reload: token must persist)');
  await page.goto(APP_URL);
  await page.waitForSelector(tid('session-card-0'));
  await page.waitForSelector(tid('home-summary'));
  await shot(page, 'home-feed');

  console.log('12. trends');
  await page.click(tid('tab-trends'));
  await page.waitForSelector(tid('screen-trends'));
  await page.waitForSelector(`${tid('trends-chart')}, ${tid('trends-locked')}`);
  await page.waitForSelector(tid('progress-total-makes'));
  await shot(page, 'trends');

  console.log('13. profile');
  await page.click(tid('tab-profile'));
  await page.waitForSelector(tid('profile-plan-badge'));
  await page.click(tid('profile-training-toggle'));
  await page.waitForTimeout(500);
  await shot(page, 'profile');
  // Daily goal: pick 100 and check Today picks it up (stored on the device, not the server).
  await page.click(tid('profile-goal-picker-100'));
  await page.click(tid('tab-home'));
  await page.waitForSelector(`${tid('home-goal')} >> text=/100 shots|Goal done/i`);
  await page.waitForSelector(`${tid('home-week-count')} >> text=/of 7 days/`);

  console.log('14. desktop width');
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.click(tid('tab-home'));
  await page.waitForSelector(tid('session-card-0'));
  await shot(page, 'home-desktop', false);

  console.log('15. logout + login');
  await page.setViewportSize({ width: WIDTH, height: HEIGHT });
  await page.click(tid('tab-profile'));
  await page.click(tid('profile-logout'));
  await page.waitForSelector(tid('screen-welcome'));
  await page.click(tid('welcome-login'));
  await page.fill(tid('login-email'), email);
  await page.fill(tid('login-password'), 'hoops-12345');
  await page.click(tid('login-submit'));
  await page.waitForSelector(tid('session-card-0'));

  console.log('16. delete account');
  await page.click(tid('tab-profile'));
  await page.click(tid('profile-delete'));
  await page.waitForSelector(tid('screen-welcome'));

  if (MOCK) {
    const r = await fetch(`${API_URL}/__events`);
    const names = (await r.json()).events.map((e) => e.name);
    console.log('events received by mock:', [...new Set(names)].join(', '));
  }

  await browser.close();
  const real = errors.filter((e) => !/favicon|DevTools|Download the React DevTools/i.test(e));
  if (real.length) {
    console.log('\nBrowser errors:\n' + real.join('\n'));
  }
  console.log('\nSMOKE OK');
}

main().catch(async (e) => {
  console.error('SMOKE FAILED:', e);
  if (currentPage) {
    console.error('url at failure:', currentPage.url());
    await currentPage.screenshot({ path: path.join(SHOTS, 'FAILURE.png') }).catch(() => {});
  }
  if (errors.length) console.error(errors.join('\n'));
  process.exit(1);
});
