#!/usr/bin/env node
// Walks through the public web demo as it will be hosted: in a folder, labelled, and asking nothing of any other address.
//   npm run export:demo && node scripts/serve-dist.mjs dist-demo 8082 /All-Net-AI
//   APP_URL=http://localhost:8082/All-Net-AI node e2e/demo.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright');
const APP_URL = (process.env.APP_URL || 'http://localhost:8082/All-Net-AI').replace(/\/$/, '');
const SHOTS = process.env.SHOTS_DIR || '/tmp/demo-shots';
const [width, height] = (process.env.SIZE || '390x844').split('x').map(Number);
fs.mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 2 });
page.setDefaultTimeout(15000);
const wrong = [];
page.on('request', (r) => { if (!r.url().startsWith(`${APP_URL}/`) && r.url() !== APP_URL && !/^(blob|data):/.test(r.url())) wrong.push(`asked ${r.url()}`); });
page.on('response', (r) => { if (r.status() >= 400) wrong.push(`${r.status()} ${r.url()}`); });
page.on('pageerror', (e) => wrong.push(e.message));
const id = (t) => page.locator(`[data-testid="${t}"]`).filter({ visible: true });
const pic = (n) => page.screenshot({ path: path.join(SHOTS, `${n}-${width}.png`) });
const labelled = async () => assert.match(await id('demo-bar').innerText(), /made-up data\. No video is analyzed/);
const playing = () => page.waitForFunction(() => [...document.querySelectorAll('video')].some((v) => !v.paused && v.currentTime > 0.1));

try {
  await page.goto(`${APP_URL}/`);
  await id('screen-welcome').waitFor();
  await labelled();
  assert.equal(await id('welcome-signup').count(), 0);
  await page.waitForTimeout(600);
  await pic('01-welcome');
  await id('welcome-privacy').click();
  await id('screen-privacy').waitFor();
  assert.match(await id('screen-privacy').innerText(), /This is a demo of Airball/);
  await page.goBack();
  await id('welcome-sample').click();
  await id('screen-sample-today').waitFor();
  await labelled();
  assert.equal(await id('sample-own').count(), 0);
  await page.waitForTimeout(1200);
  await pic('02-sample');
  await id('sample-review').click();
  // Clips start by themselves, the next one too.
  await playing();
  await labelled();
  await pic('03-review');
  // The rim must be in the frame, both in the full view and close up.
  const rim = () => page.evaluate(() => {
    const v = [...document.querySelectorAll('video')].pop();
    const c = v.getBoundingClientRect();
    const f = document.querySelector('[data-testid="review-media"]').getBoundingClientRect();
    return { x: (c.left + 0.806 * c.width - f.left) / f.width, y: (c.top + 0.242 * c.height - f.top) / f.height, shape: c.width / c.height, bottom: f.bottom };
  });
  for (const step of ['full', 'close']) {
    if (step === 'close') await id('review-zoom').click();
    await page.waitForTimeout(400);
    const r = await rim();
    assert.ok(r.x > 0.1 && r.x < 0.95 && r.y > 0.08 && r.y < 0.6 && Math.abs(r.shape - 9 / 16) < 0.02 && r.bottom <= height, `${step}: ${JSON.stringify(r)}`);
    await pic(`03-review-${step}`);
  }
  await id('review-zoom').click();
  for (let i = 0; i < 12; i++) {
    await id('review-pending').getByText(`${12 - i} to call`).waitFor();
    if (i === 1) await playing();
    await page.waitForTimeout(450);
    await id(i % 3 ? 'review-made' : 'review-missed').click();
  }
  await id('screen-recap').waitFor();
  await id('recap-code').waitFor();
  await labelled();
  assert.equal(await id('recap-own').count(), 0);
  await page.waitForTimeout(2600);
  await pic('04-recap');
  // Inner links open, the calls are still there, and the screens for adding a video are not.
  await page.goto(`${APP_URL}/sample`);
  await id('sample-recap').waitFor();
  for (const link of ['/film', '/film/record', '/signup', '/server']) {
    await page.goto(APP_URL + link);
    await id('demo-bar').waitFor();
    await page.waitForTimeout(500);
    for (const t of ['film-home', 'screen-films', 'screen-signup', 'screen-server']) assert.equal(await id(t).count(), 0, `${t} at ${link}`);
  }
  await pic('05-blocked');
  assert.deepEqual(wrong, []);
  console.log('DEMO OK');
} catch (e) {
  await pic('FAILURE');
  console.error(page.url(), wrong);
  throw e;
} finally {
  await browser.close();
}
