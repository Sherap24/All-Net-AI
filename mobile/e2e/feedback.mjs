#!/usr/bin/env node
// Checks "Send feedback" in a build that sends by itself. The other end is played by this script; nothing is really sent.
//
//   EXPO_PUBLIC_API_URL=none EXPO_PUBLIC_FEEDBACK_URL=https://feedback.example/exec npx expo export -p web
//   node scripts/serve-dist.mjs dist 8081 & APP_URL=http://localhost:8081 node e2e/feedback.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)('playwright');
const APP_URL = (process.env.APP_URL || 'http://localhost:8081').replace(/\/$/, '');
const TO = process.env.FEEDBACK_URL || 'https://feedback.example/exec';
const SHOTS = process.env.SHOTS_DIR || '/tmp/feedback-shots';
fs.mkdirSync(SHOTS, { recursive: true });

// The real script, with Google's services replaced.
const mails = [];
let quota = 100;
const kept = new Map();
const google = vm.createContext({
  console,
  CacheService: { getScriptCache: () => ({ get: (k) => kept.get(k) ?? null, put: (k, v) => kept.set(k, v) }) },
  MailApp: { getRemainingDailyQuota: () => quota, sendEmail: (m) => mails.push(m) },
  Session: { getEffectiveUser: () => ({ getEmail: () => 'owner@example.com' }) },
  Utilities: { newBlob: (data, type, name) => ({ data, type, name }), formatDate: () => '2026-12-25-0000' },
  ContentService: { MimeType: { JSON: 'json' }, createTextOutput: (t) => ({ setMimeType: () => ({ getContent: () => t }) }) },
});
vm.runInContext(fs.readFileSync(new URL('../feedback/Code.gs', import.meta.url), 'utf8'), google);
const script = (contents) => google.doPost({ postData: { contents } }).getContent();

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
page.setDefaultTimeout(15000);
let online = false;
await page.route(TO, (r) => (online ? r.fulfill({ body: script(r.request().postData()), contentType: 'application/json', headers: { 'access-control-allow-origin': '*' } }) : r.abort()));
const id = (t) => page.locator(`[data-testid="${t}"]`);
const pic = (n) => page.screenshot({ path: path.join(SHOTS, `${n}.png`) });

try {
  await page.goto(`${APP_URL}/film`);
  await id('film-feedback').click();
  await pic('01-empty');
  await id('feedback-note').fill('The rim was hard to find.\nSam');

  // Offline: it says so, and the words are still there after the app is closed.
  await id('feedback-send').click();
  await id('feedback-error').waitFor();
  assert.match(await id('feedback-error').innerText(), /didn't send.*saved/s);
  await pic('02-offline');
  await page.reload();
  await page.waitForFunction(() => document.querySelector('[data-testid="feedback-note"]')?.value.startsWith('The rim'));

  // Too many today.
  online = true;
  quota = 0;
  await id('feedback-send').click();
  await page.getByText('again tomorrow').waitFor();
  assert.equal(mails.length, 0);

  quota = 100;
  await id('feedback-send').click();
  await id('feedback-sent').waitFor();
  await pic('03-sent');
  assert.equal(mails.length, 1);
  assert.equal(mails[0].to, 'owner@example.com');
  assert.match(mails[0].body, /^The rim was hard to find\.\nSam\n/);
  assert.match(mails[0].body, /Sessions: 0/);
  assert.deepEqual(JSON.parse(mails[0].attachments[0].data).sessions, []);
  await id('feedback-done').click();
  await id('film-feedback').click();
  assert.equal(await id('feedback-note').inputValue(), '');

  // The script counts a session's shots, refuses anything else, and stops one phone from flooding the inbox.
  const good = { format: 'airball-results', install: 'a'.repeat(16), note: '', app: '1', system: 'x', sessions: [{ createdAt: '2026-12-24T01:00:00Z', shots: [{ call: 'made', app: 'missed' }, { call: 'missed' }, { call: null, app: 'unsure' }] }] };
  assert.equal(script(JSON.stringify(good)), '{"ok":true}');
  assert.match(mails[1].body, /\(No message\)[^]*Shots: 1 made, 1 missed, 1 without a call\nApp calls the player changed: 1/);
  for (const bad of ['', '{', 'null', '{}', JSON.stringify({ ...good, install: 'x' })]) assert.match(script(bad), /"ok":false/);
  for (let i = 0; i < 20; i++) script(JSON.stringify(good));
  assert.equal(mails.length, 11);
  console.log('FEEDBACK OK');
} catch (e) {
  await pic('FAILURE');
  throw e;
} finally {
  await browser.close();
}
