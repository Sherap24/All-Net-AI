#!/usr/bin/env node
// Walks through shots the app calls by itself, in the web build. Browsers have no ball detector, so a stand-in here
// gives balls that go in, miss, or land on the edge, in turn. The rules and the screens are the app's own.
// Build and serve the app as in film.mjs, then:
//
//   VIDEO=clip.webm APP_URL=http://localhost:8081 node e2e/film-calls.mjs
//
// VIDEO as in film.mjs, with at least four shots to find (a clip joined to itself will do). RIM=x,y is where its rim is.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright');
const APP_URL = (process.env.APP_URL || 'http://localhost:8081').replace(/\/$/, '');
const SHOTS = process.env.SHOTS_DIR || '/tmp/film-calls';
const [RX, RY] = (process.env.RIM || '0.806,0.242').split(',').map(Number);
fs.mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: Number(process.env.WIDTH || 390), height: Number(process.env.HEIGHT || 844) }, deviceScaleFactor: 2 });
page.setDefaultTimeout(20000);
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
await page.addInitScript(() => {
  let n = 0;
  globalThis.__airballBalls = async (_uri, _area, from) => {
    const x = [0, 0.9, 0.45, -1][n++ % 4];
    const times = Array.from({ length: 48 }, (_, i) => from + i / 30);
    await new Promise((r) => setTimeout(r, 700));
    const y = (i) => -2 + 2 * (i / 30) + 10.5 * (i / 30) ** 2;
    return { times, close() {}, find: async (moments) => moments.filter((i) => y(i) < 3.3).flatMap((i) => [i, x / 6 + 0.5, (y(i) + 2.6) / 6, 0.08, 0.08, 0.9]) };
  };
});
const id = (t) => page.locator(`[data-testid="${t}"]`).last();
const text = (t) => id(t).innerText();
const pic = (n) => page.screenshot({ path: path.join(SHOTS, `${n}.png`) });

try {
  await page.goto(`${APP_URL}/film`);
  const chooser = page.waitForEvent('filechooser');
  await id('film-pick').click();
  await (await chooser).setFiles(process.env.VIDEO);
  await id('screen-film-rim').waitFor();
  await page.waitForTimeout(1500);
  const c = await id('rim-canvas').boundingBox();
  await page.mouse.click(c.x + c.width * RX, c.y + c.height * RY);
  await id('rim-save').click();
  await page.getByText('Calling your shots').waitFor({ timeout: 90000 });
  await page.waitForTimeout(1600);
  await pic('01-calling');

  // Only the one it could not tell comes to the player.
  await id('screen-film').waitFor({ timeout: 60000 });
  await page.waitForTimeout(1200);
  await pic('02-unsure');
  assert.match(await text('film-title'), /Shot 3 of/i);
  assert.match(await text('film-line'), /could not tell/);
  const total = Number(/of (\d+)/i.exec(await text('film-title'))[1]);
  assert.ok(total >= 4, `${total} shots found`);
  for (let i = 2; i < total; i += 4) {
    await page.waitForTimeout(500);
    await id('film-made').click();
  }
  await id('screen-film-recap').waitFor();
  await page.waitForTimeout(500);
  const unsure = Math.floor((total + 1) / 4);
  const byApp = total - unsure;
  const makes = Math.ceil(total / 4) + unsure;
  assert.match(await text('film-recap-tally'), new RegExp(`${makes} of ${total} went in`));
  assert.equal(await text('film-recap-who'), `The app called ${byApp} shots.`);
  await pic('03-recap');

  // Turning a miss into a make works, and shows.
  await id('recap-shot-2').click();
  await page.waitForTimeout(600);
  assert.match(await text('film-line'), /Miss at/);
  await id('film-made').click();
  await id('film-undo').click();
  await page.waitForTimeout(600);
  await id('film-made').click();
  assert.match(await text('film-line'), /Make at/);
  await page.locator('[data-testid="film-next"]').last().click();
  await page.waitForTimeout(500);
  await page.locator('[data-testid="film-prev"]').last().click();
  await page.waitForTimeout(500);
  assert.match(await text('film-line'), /app said miss/);
  await pic('04-changed');
  await id('film-back').click();
  await id('screen-film-recap').waitFor();
  await page.waitForTimeout(400);
  assert.equal(await text('film-recap-who'), `The app called ${byApp} shots. You changed 1.`);
  assert.equal(await id('recap-shot-2').getAttribute('aria-label'), 'Shot 2, make, changed by you');

  // So does taking a miss out, and undoing that takes it back.
  await id('recap-shot-4').click();
  await page.waitForTimeout(600);
  await id('film-remove-shot').click();
  await id('film-undo').click();
  await page.waitForTimeout(500);
  await id('film-remove-shot').click();
  await page.waitForTimeout(500);
  await id('film-back').click();
  await id('screen-film-recap').waitFor();
  await page.waitForTimeout(400);
  assert.equal(await text('film-recap-who'), `The app called ${byApp} shots. You changed 1 and removed 1.`);
  await pic('05-recap-changed');
  assert.deepEqual(errors.filter((e) => !/interrupted (by a call to pause|because the media was removed)|wake lock/i.test(e)), []);
  console.log('CALLS OK');
} catch (e) {
  await pic('FAILURE');
  console.error(page.url(), errors);
  throw e;
} finally {
  await browser.close();
}
