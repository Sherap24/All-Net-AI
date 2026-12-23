#!/usr/bin/env node
// Clumsy and impatient use of "Your shots" in the web build: double taps, tapping the rim before the
// video is measured, moving the rim after everything was called. Each check gets its own page.
// Build and serve the app as in film.mjs, then:
//
//   VIDEO=clip.webm TALL=upright.webm APP_URL=http://localhost:8081 node e2e/film-taps.mjs
//
// VIDEO as in film.mjs, with at least two shots to find (a clip joined to itself will do). RIM=x,y is where its rim is.
// TALL is an upright video, with TALL_RIM=x,y. ONLY=name runs one check.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright');
const APP_URL = (process.env.APP_URL || 'http://localhost:8081').replace(/\/$/, '');
const point = (v, d) => (v || d).split(',').map(Number);
const RIM = point(process.env.RIM, '0.806,0.242');
const TALL_RIM = point(process.env.TALL_RIM, '0.5,0.242');

const browser = await chromium.launch();

async function open(video, init) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(20000);
  if (init) await page.addInitScript(init);
  await page.goto(`${APP_URL}/film`);
  const id = (t) => page.locator(`[data-testid="${t}"]`).last();
  const chooser = page.waitForEvent('filechooser');
  await id('film-pick').click();
  await (await chooser).setFiles(video);
  await id('screen-film-rim').waitFor();
  return { page, id };
}
async function tapRim({ page, id }, [x, y]) {
  const c = await id('rim-canvas').boundingBox();
  await page.mouse.click(c.x + c.width * x, c.y + c.height * y);
}
/** Up to the first question, with at least two shots found. */
async function toFirstShot(video = process.env.VIDEO) {
  const at = await open(video);
  await at.page.waitForTimeout(1500);
  await tapRim(at, RIM);
  await at.id('rim-save').click();
  await at.id('film-made').waitFor({ timeout: 60000 });
  const total = Number(/of (\d+)/i.exec(await at.id('film-title').innerText())[1]);
  assert.ok(total >= 2, `${total} shots found, this needs two`);
  return { ...at, total };
}
/** Two taps 120 ms apart in the same place, whatever is there by then. */
async function doubleTap({ page, id }, name) {
  const b = await id(name).boundingBox();
  // Off the middle: the two calls are quarter circles in square boxes.
  const [x, y] = [b.x + b.width / 2, b.y + b.height * 0.55];
  await page.mouse.click(x, y);
  await page.waitForTimeout(120);
  await page.mouse.click(x, y);
  await page.waitForTimeout(500);
}

const checks = {
  async 'a double tap on Make calls one shot'() {
    const at = await toFirstShot();
    await doubleTap(at, 'film-made');
    assert.match(await at.id('film-tally').innerText(), /1 of 1 went in/);
    await at.id('film-made').click();
    if (at.total === 2) await at.id('screen-film-recap').waitFor();
  },
  async 'a double tap on Not a shot removes one shot'() {
    const at = await toFirstShot();
    await doubleTap(at, 'film-remove-shot');
    assert.match(await at.id('film-title').innerText(), new RegExp(`of ${at.total - 1}`, 'i'));
  },
  async 'a double tap on a video opens it once'() {
    const at = await toFirstShot();
    await at.id('film-back').click();
    await at.id('film-row-0').waitFor();
    await at.page.waitForTimeout(500);
    await at.page.evaluate(() => {
      const row = document.querySelector('[data-testid="film-row-0"]');
      row.click();
      row.click();
    });
    await at.id('screen-film').waitFor();
    await at.page.waitForTimeout(500);
    assert.equal(await at.page.locator('[data-testid="screen-film"]').count(), 1);
  },
  async 'the rim lands where it was tapped, however early'() {
    // Measuring takes a while on a slow phone.
    const at = await open(process.env.TALL, () => {
      const p = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'currentTime');
      Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', { ...p, set(v) { this.isConnected ? p.set.call(this, v) : setTimeout(() => p.set.call(this, v), 2500); } });
    });
    await at.page.waitForTimeout(600);
    const stage = await at.id('film-stage').boundingBox();
    // The picture fills the height or the width of the stage, whichever is tighter.
    const w = Math.min(stage.width, (stage.height * 268) / 478);
    const h = (w * 478) / 268;
    const want = [stage.x + (stage.width - w) / 2 + w * TALL_RIM[0], stage.y + (stage.height - h) / 2 + h * TALL_RIM[1]];
    await at.page.mouse.click(stage.x + stage.width / 2, stage.y + stage.height / 2);
    await at.page.waitForTimeout(4000);
    if (await at.id('rim-save').isEnabled()) assert.fail('took a tap before it knew the shape of the picture');
    await at.page.mouse.click(...want);
    assert.equal(await at.id('rim-save').isEnabled(), true);
  },
  async 'a picture that cannot be saved does not lose the shape of the video'() {
    const at = await open(process.env.TALL, () => {
      HTMLCanvasElement.prototype.toDataURL = () => { throw new Error('full'); };
    });
    await at.page.waitForTimeout(1500);
    const c = await at.id('rim-canvas').boundingBox();
    assert.ok(c.height > c.width, `upright video shown as ${c.width}x${c.height}`);
  },
  async 'moving the rim after calling every shot does not say there were none'() {
    const at = await toFirstShot();
    for (let i = 0; i < at.total; i++) {
      await at.page.waitForTimeout(600);
      await at.id('film-made').click();
    }
    await at.id('recap-shot-1').click();
    await at.id('film-move-rim').click();
    await at.id('screen-film-rim').waitFor();
    await at.id('rim-save').click();
    await at.id('find-count').waitFor();
    await at.id('find-count').waitFor({ state: 'detached', timeout: 60000 });
    assert.match(await at.page.locator('[data-testid="screen-film-find"]').innerText(), /no new shots/i);
  },
};

const run = Object.entries(checks).filter(([name]) => !process.env.ONLY || name.includes(process.env.ONLY));
const results = await Promise.allSettled(run.map(([, fn]) => fn()));
await browser.close();
results.forEach((r, i) => console.log(`${r.status === 'fulfilled' ? 'ok    ' : 'FAILED'} ${run[i][0]}${r.reason ? `\n         ${String(r.reason.message).split('\n')[0]}` : ''}`));
if (results.some((r) => r.status === 'rejected')) process.exit(1);
console.log('FILM TAPS OK');
