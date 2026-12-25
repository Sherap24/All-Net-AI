#!/usr/bin/env node
// Walks through "Your shots" in the web build: choose a video, mark the rim, let it find
// the shots, slow it down, come in close, mark shots, undo, replay, delete. No server is needed. Build and serve the app first:
//
//   npx expo export -p web && node scripts/serve-dist.mjs dist 8081
//   VIDEO=/path/to/clip.webm APP_URL=http://localhost:8081 node e2e/film.mjs
//
// VIDEO must be something Chromium can play (WebM) and at least 8 seconds long.
// SHOTS is how many shots it must find at least; the walk needs two.
// RIM=x,y is where to tap, as fractions of the picture. WIDTH, HEIGHT and SHOTS_DIR as in smoke.mjs.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright');
const APP_URL = (process.env.APP_URL || 'http://localhost:8081').replace(/\/$/, '');
const SHOTS = process.env.SHOTS_DIR || '/tmp/film-shots';
const [RX, RY] = (process.env.RIM || '0.806,0.242').split(',').map(Number);
const WIDTH = Number(process.env.WIDTH || 390);
const HEIGHT = Number(process.env.HEIGHT || 844);
fs.mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: WIDTH, height: HEIGHT }, deviceScaleFactor: 2 });
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
page.on('dialog', (d) => d.accept());
const id = (t) => page.locator(`[data-testid="${t}"]`);
const pic = (n) => page.screenshot({ path: path.join(SHOTS, `${n}.png`) });
const video = () => page.evaluate(() => { const v = [...document.querySelectorAll('video')].at(-1); return { t: v.currentTime, rate: v.playbackRate, paused: v.paused, end: v.duration }; });
const text = (t) => id(t).innerText();
const seek = async (f) => { const b = await id('film-timeline').boundingBox(); await page.mouse.click(b.x + 20 + (b.width - 40) * f, b.y + b.height / 2); await page.waitForTimeout(300); };

try {
  await page.goto(`${APP_URL}/film`);
  await id('film-home').waitFor();
  await pic('01-empty');
  const chooser = page.waitForEvent('filechooser');
  await id('film-pick').click();
  await (await chooser).setFiles(process.env.VIDEO);

  await id('screen-film-rim').waitFor();
  await page.waitForTimeout(1500); // the first picture and the video's proportions
  assert.equal(await id('rim-save').isDisabled(), true);
  const c = await id('rim-canvas').boundingBox();
  await page.mouse.click(c.x + c.width * RX, c.y + c.height * RY);
  await pic('02-rim');
  await page.setViewportSize({ width: HEIGHT, height: WIDTH });
  await page.waitForTimeout(400);
  await pic('02-rim-sideways');
  await page.setViewportSize({ width: WIDTH, height: HEIGHT });
  await id('rim-bigger').click();
  await id('rim-save').click();

  // Searching the video for shots, then calling the first one it found.
  await id('screen-film-find').waitFor();
  await pic('02-finding');
  await id('screen-film').waitFor({ timeout: 60000 });
  await page.waitForTimeout(1500);
  await pic('02-review');
  const found = Number(/of (\d+)/i.exec(await text('film-title'))[1]);
  assert.ok(found >= Number(process.env.SHOTS || 1), `${found} shots found`);
  assert.match(await text('film-title'), /Shot 1 of/i);
  assert.equal((await video()).paused, false);
  await id('film-made').click();
  assert.match(await text('film-tally'), /1 of 1 went in/);
  if (found > 1) assert.match(await text('film-title'), /Shot 2 of/i);
  await id('film-undo').click();
  assert.match(await text('film-title'), /Shot 1 of/i);
  // Clear them all, for the marking by hand below.
  for (let i = 0; i < found; i++) await id('film-remove-shot').click();
  assert.match(await text('film-tally'), /No shots marked yet/);

  await id('screen-film').waitFor();
  await page.waitForTimeout(800);
  await pic('03-close-up');
  assert.match(await id('film-rim').innerText(), /Full court/);
  await id('film-rim').click();

  await id('film-speed-1-4').click();
  await id('film-play').click();
  const a = await video();
  await page.waitForTimeout(2000);
  const b = await video();
  assert.equal(b.rate, 0.25);
  assert.ok(b.t - a.t > 0.2 && b.t - a.t < 0.9, `quarter speed moved ${b.t - a.t} s in 2 s`);
  await id('film-play').click();

  await id('film-step').click();
  await page.waitForTimeout(200);
  const s = await video();
  await id('film-step').click();
  await page.waitForTimeout(200);
  assert.ok(Math.abs((await video()).t - s.t - 1 / 30) < 0.005, 'one frame at a time');

  await seek(0.3);
  await id('film-made').click();
  await seek(0.6);
  await id('film-missed').click();
  assert.match(await text('film-tally'), /1 of 2 went in/);
  await seek(0.9);
  await id('film-made').click();
  assert.match(await text('film-tally'), /2 of 3/);
  await id('film-undo').click();
  assert.match(await text('film-tally'), /1 of 2/);
  await pic('04-marked');

  await id('film-prev').click();
  assert.match(await text('film-title'), /Shot 2 of 2/i);
  await id('film-speed-1x').click();
  await page.waitForTimeout(5000);
  const r = await video();
  const mark = r.end * 0.6;
  assert.ok(!r.paused && r.t > mark - 3.2 && r.t < mark + 1.2, `the shot repeats, at ${r.t} for a mark at ${mark}`);
  await id('film-rim').click();
  await page.waitForTimeout(300);
  await pic('05-shot-close-up');
  await id('film-made').click();
  assert.match(await text('film-tally'), /2 of 2/);
  await id('film-remove-shot').click();
  assert.match(await text('film-tally'), /1 of 1/);

  await page.setViewportSize({ width: HEIGHT, height: WIDTH });
  await page.waitForTimeout(400);
  await pic('06-sideways');
  await page.setViewportSize({ width: WIDTH, height: HEIGHT });

  await id('film-back').click();
  await id('film-row-0').waitFor();
  await page.waitForTimeout(300);
  await pic('07-list');

  // Without an address to send to, the feedback goes in a file with the calls in it and nothing about where the video is.
  const download = page.waitForEvent('download');
  await id('film-feedback').click();
  await id('feedback-note').fill('Nice app');
  await id('feedback-send').click();
  const sent = await download;
  assert.match(sent.suggestedFilename(), /^airball-results-\d{4}-\d\d-\d\d\.json$/);
  const raw = fs.readFileSync(await sent.path(), 'utf8');
  const results = JSON.parse(raw);
  assert.equal(results.note, 'Nice app');
  assert.match(results.install, /^[a-z0-9]{16}$/);
  assert.deepEqual(results.sessions.map((x) => x.shots.map((m) => m.call)), [['made']]);
  assert.doesNotMatch(raw, /blob:|file:|thumb/);
  await id('feedback-close').click();
  await id('film-row-0').waitFor();

  // Everything in it has a call, so it opens on the recap. A call changed from there changes the numbers.
  await id('film-row-0').click();
  assert.match(await text('film-recap-tally'), /1 of 1 went in/);
  assert.match(await text('film-recap-pct'), /100%/);
  await id('recap-shot-1').click();
  await id('film-missed').click();
  await id('film-back').click();
  await page.waitForTimeout(300);
  assert.match(await text('film-recap-tally'), /0 of 1 went in/);
  await id('recap-delete').click();
  await id('film-tips').waitFor();

  // Calling the last shot that was found ends on the recap.
  const again = page.waitForEvent('filechooser');
  await id('film-pick').click();
  await (await again).setFiles(process.env.VIDEO);
  await id('screen-film-rim').waitFor();
  await page.waitForTimeout(1500);
  const d = await id('rim-canvas').boundingBox();
  await page.mouse.click(d.x + d.width * RX, d.y + d.height * RY);
  await page.waitForTimeout(400);
  await pic('08-rim-close');
  await id('rim-save').click();
  await id('screen-film').waitFor({ timeout: 60000 });
  // The ring is a little smaller than the first time, so the count can differ.
  const total = Number(/of (\d+)/i.exec(await text('film-title'))[1]);
  for (let i = 0; i < total; i++) {
    await page.waitForTimeout(300);
    await id(i % 3 ? 'film-made' : 'film-missed').click();
    if (i === 1 && total > 2) {
      await page.waitForTimeout(1200);
      await pic('09-asking');
      await page.setViewportSize({ width: HEIGHT, height: WIDTH });
      await page.waitForTimeout(500);
      await pic('09-asking-sideways');
      await page.setViewportSize({ width: WIDTH, height: HEIGHT });
    }
  }
  await id('screen-film-recap').waitFor();
  await page.waitForTimeout(500);
  await pic('10-recap');
  await id('recap-watch-missed').click();
  await page.waitForTimeout(1500);
  const misses = Math.ceil(total / 3);
  assert.equal(await page.locator('[data-testid^="film-shot-"]').count(), misses);
  await pic('11-misses');
  await id('film-back').click();
  await id('screen-film-recap').waitFor();

  // What was shot, a note, and the results without the video.
  await id('recap-kind-three').click();
  await id('recap-note').fill('Left, "tired" legs');
  await page.waitForTimeout(700);
  await id('recap-free-up').click();
  await id('recap-freed').waitFor();
  assert.equal(await id('recap-whole').count() + await id('recap-watch-made').count(), 0);
  assert.equal(await id('recap-note').inputValue(), 'Left, "tired" legs');
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, '12-recap-freed.png') });
  await id('recap-close').click();
  await page.waitForTimeout(500);
  await pic('13-list');

  // All sessions together, and every shot as a spreadsheet.
  const makes = total - misses;
  await id('film-progress').click();
  assert.match(await text('progress-tally'), new RegExp(`${makes} of ${total} judged`));
  await id('progress-kind-three').click();
  assert.match(await text('progress-tally'), new RegExp(`${makes} of ${total} judged`));
  await pic('14-progress');
  const sheet = page.waitForEvent('download');
  await id('progress-export').click();
  const csv = fs.readFileSync(await (await sheet).path(), 'utf8');
  assert.equal(csv.trim().split('\r\n').length, total + 1);
  assert.match(csv, /Threes,"Left, ""tired"" legs",1,[\d.]+,Miss/);
  await id('progress-close').click();
  // The results open again, and the screens that need the video lead back to them.
  await id('film-row-0').click();
  await id('recap-freed').waitFor();
  // Complaints only browsers have: a pause or a closed screen that overtakes a play, and headless Chromium refusing to keep the screen on.
  assert.deepEqual(errors.filter((e) => !/interrupted (by a call to pause|because the media was removed)|wake lock/i.test(e)), []);
  console.log('FILM OK');
} catch (e) {
  await pic('FAILURE');
  console.error(page.url(), errors);
  throw e;
} finally {
  await browser.close();
}
