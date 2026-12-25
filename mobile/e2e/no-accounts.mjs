#!/usr/bin/env node
// Checks a build without a server: no way to sign up, log in or connect to one, even by link.
//
//   EXPO_PUBLIC_API_URL=none npx expo export -p web && node scripts/serve-dist.mjs dist 8081
//   APP_URL=http://localhost:8081 node e2e/no-accounts.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright');
const APP_URL = (process.env.APP_URL || 'http://localhost:8081').replace(/\/$/, '');
const SHOTS = process.env.SHOTS_DIR || '/tmp/no-accounts-shots';
fs.mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
page.setDefaultTimeout(15000);
const away = [];
page.on('request', (r) => { if (!r.url().startsWith(APP_URL) && !/^(blob|data):/.test(r.url())) away.push(r.url()); });
const id = (t) => page.locator(`[data-testid="${t}"]`);
const pic = (n) => page.screenshot({ path: path.join(SHOTS, `${n}.png`) });

try {
  await page.goto(APP_URL);
  await id('screen-welcome').waitFor();
  // An address left by an earlier build does not bring accounts back.
  await page.evaluate(() => localStorage.setItem('allnet_server_v1', 'https://hoops.example.com'));
  for (const link of ['/', '/server', '/signup', '/login']) {
    await page.goto(APP_URL + link);
    await id('screen-welcome').waitFor();
    for (const t of ['welcome-server', 'welcome-login', 'screen-server', 'screen-signup', 'screen-login']) assert.equal(await id(t).count(), 0, `${t} at ${link}`);
  }
  await pic('01-welcome');
  await id('welcome-privacy').click();
  await id('screen-privacy').waitFor();
  assert.match(await id('screen-privacy').innerText(), /no accounts and no server/);
  await pic('02-privacy');
  await page.goBack();
  await id('welcome-signup').click();
  await id('film-home').waitFor();
  assert.deepEqual(away, []);
  console.log('NO ACCOUNTS OK');
} catch (e) {
  await pic('FAILURE');
  console.error(page.url());
  throw e;
} finally {
  await browser.close();
}
