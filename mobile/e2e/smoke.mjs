#!/usr/bin/env node
// Playwright smoke test of the web build.
//
//   APP_URL=http://localhost:8081 API_URL=http://localhost:8000 node e2e/smoke.mjs
//
// APP_URL: where the web export is served (built with EXPO_PUBLIC_API_URL pointing at the API).
// API_URL: only used to read the mock's /__events (skipped automatically against the real backend).
// VIDEO: path to a video to upload (default: a tiny generated placeholder file; fine for the mock,
//        use a real clip against the real backend). SHOTS_DIR: screenshot folder.
// ANALYZE_TIMEOUT_MS: how long to wait for analysis (default 60 s; raise it for the real backend).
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

let currentPage = null;
async function main() {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: WIDTH, height: HEIGHT }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  currentPage = page;
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text()}`);
  });
  page.on('dialog', (d) => d.accept());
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
  await page.click(tid('new-upload'));

  console.log('5. hoop confirm');
  await page.waitForSelector(tid('screen-hoop'));
  await page.waitForSelector(tid('hoop-box'), { timeout: 60000 });
  await page.waitForTimeout(500);
  await shot(page, 'hoop-proposed');
  // Draw a new box by dragging on the frame.
  const canvas = await page.locator(tid('hoop-canvas')).boundingBox();
  if (!canvas) throw new Error('no hoop canvas');
  const sx = canvas.x + canvas.width * 0.6;
  const sy = canvas.y + canvas.height * 0.32;
  await page.mouse.move(sx, sy);
  await page.mouse.down();
  await page.mouse.move(sx + canvas.width * 0.12, sy + canvas.height * 0.08, { steps: 8 });
  await page.mouse.up();
  await page.waitForSelector(tid('hoop-reset'));
  await shot(page, 'hoop-drawn');
  await page.click(tid('hoop-confirm'));

  console.log('6. processing');
  await page.waitForSelector(tid('screen-processing'));
  await page.waitForSelector(`${tid('processing-pct')} >> text=/[1-9]\\d*%/`, { timeout: ANALYZE_TIMEOUT });
  await shot(page, 'processing');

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
  await shot(page, 'shot-sheet', false);
  await page.click(tid('correct-not_a_shot'));
  await page.waitForSelector(tid('correct-undo'));
  await shot(page, 'shot-sheet-corrected', false);
  await page.click(tid('shot-sheet-close'));
  await page.waitForSelector(tid(`shot-corrected-${firstId}`));

  console.log('9. report a missed shot');
  await page.click(tid('missed-open'));
  await page.fill(tid('missed-time'), '0:12');
  await page.click(tid('missed-label-made'));
  await page.click(tid('missed-submit'));
  await page.waitForSelector(tid('toast'));
  await shot(page, 'session-after-corrections');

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
  await shot(page, 'trends');

  console.log('13. profile');
  await page.click(tid('tab-profile'));
  await page.waitForSelector(tid('profile-plan-badge'));
  await page.click(tid('profile-training-toggle'));
  await page.waitForTimeout(500);
  await shot(page, 'profile');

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

  try {
    const r = await fetch(`${API_URL}/__events`);
    if (r.ok) {
      const names = (await r.json()).events.map((e) => e.name);
      console.log('events received by mock:', [...new Set(names)].join(', '));
    }
  } catch {
    // real backend: no debug endpoint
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
