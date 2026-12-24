// Renders every launcher, splash, web and Play Store image and the two painted scenes from scenes.mjs.
// Usage: node scripts/brand/render.mjs [play-store-dir]   (needs Playwright with Chromium)
import { createRequire } from 'node:module';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { crc32, deflateSync } from 'node:zlib';

import { PAINT, city, hoop, mark, park } from './scenes.mjs';

const require = createRequire(import.meta.url);
let chromium;
try {
  ({ chromium } = require('playwright'));
} catch {
  throw new Error('Playwright was not found. Install it, or point NODE_PATH at a folder that has it.');
}

const root = join(dirname(fileURLToPath(import.meta.url)), '../..');
const assets = join(root, 'assets');
const icons = join(root, 'public/icons');
const play = process.argv[2];
const BG = PAINT.sky;

const art = mark();
const mono = mark({ flat: '#FFFFFF' });

const uri = (f, type) => `data:${type};base64,${readFileSync(f).toString('base64')}`;

/** The mark on a 1024 grid, scaled about the centre. `bg` null means transparent. */
const svg = (px, { art: drawing = art, scale = 1, bg = null, radius = 0 } = {}) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${px}" height="${px}" viewBox="0 0 1024 1024" style="display:block">` +
  (bg ? `<rect width="1024" height="1024" rx="${radius}" fill="${bg}"/>` : '') +
  `<g transform="translate(512 512) scale(${scale}) translate(-512 -512)">${drawing}</g></svg>`;

const browser = await chromium.launch();
const page = await browser.newPage();

async function shot(file, w, h, body, transparent = false) {
  await page.setViewportSize({ width: w, height: h });
  await page.setContent(`<body style="margin:0;background:${transparent ? 'transparent' : BG}">${body}</body>`);
  await page.evaluate(() => document.fonts.ready);
  writeFileSync(file, await page.screenshot(file.endsWith('.jpg') ? { type: 'jpeg', quality: 88 } : { omitBackground: transparent }));
  console.log(`${file} ${w}x${h}`);
}

/** Google Play asks for a 32-bit icon, and Chromium drops the alpha channel from an opaque screenshot. */
async function addAlphaChannel(file, size) {
  const rgba = await page.evaluate(
    async ([src, n]) => {
      const img = new Image();
      img.src = src;
      await img.decode();
      const ctx = Object.assign(document.createElement('canvas'), { width: n, height: n }).getContext('2d');
      ctx.drawImage(img, 0, 0);
      return Array.from(ctx.getImageData(0, 0, n, n).data);
    },
    [uri(file, 'image/png'), size],
  );
  const chunk = (type, data) => {
    const body = Buffer.concat([Buffer.from(type), data]);
    const out = Buffer.alloc(body.length + 8);
    out.writeUInt32BE(data.length, 0);
    body.copy(out, 4);
    out.writeUInt32BE(crc32(body), body.length + 4);
    return out;
  };
  const rows = Buffer.alloc(size * (size * 4 + 1));
  for (let y = 0; y < size; y++) rows.set(rgba.slice(y * size * 4, (y + 1) * size * 4), y * (size * 4 + 1) + 1);
  const head = Buffer.alloc(13);
  head.writeUInt32BE(size, 0);
  head.writeUInt32BE(size, 4);
  head.set([8, 6, 0, 0, 0], 8);
  const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  writeFileSync(
    file,
    Buffer.concat([signature, chunk('IHDR', head), chunk('IDAT', deflateSync(rows)), chunk('IEND', Buffer.alloc(0))]),
  );
}

mkdirSync(join(assets, 'court'), { recursive: true });
await shot(join(assets, 'court/park.jpg'), 1080, 1920, park());
await shot(join(assets, 'court/city.jpg'), 1080, 520, city());
await shot(join(assets, 'court/hoop.png'), 880, 960, hoop(), true);

// Android adaptive icon layers. The mark stays at scale 1: it already fills the safe circle.
await shot(join(assets, 'android-icon-foreground.png'), 1024, 1024, svg(1024), true);
await shot(join(assets, 'android-icon-background.png'), 1024, 1024, svg(1024, { art: '', bg: BG }));
await shot(join(assets, 'android-icon-monochrome.png'), 1024, 1024, svg(1024, { art: mono }), true);

// Full-bleed icons. 1.26 keeps the mark inside the 80% circle that maskable web icons promise.
const full = { bg: BG, scale: 1.26 };
await shot(join(assets, 'icon.png'), 1024, 1024, svg(1024, full));
await shot(join(icons, 'icon-512.png'), 512, 512, svg(512, full));
await shot(join(icons, 'icon-192.png'), 192, 192, svg(192, full));
await shot(join(icons, 'apple-touch-icon.png'), 180, 180, svg(180, full));
await shot(join(assets, 'favicon.png'), 48, 48, svg(48, { bg: BG, scale: 1.48, radius: 200 }), true);

// Splash: mark only. app.json draws it 144dp wide, well inside Android 12's 192dp circle.
await shot(join(assets, 'splash-icon.png'), 1024, 1024, svg(1024, { scale: 1.55 }), true);

if (play) {
  mkdirSync(play, { recursive: true });
  await shot(join(play, 'icon-512.png'), 512, 512, svg(512, full));
  await addAlphaChannel(join(play, 'icon-512.png'), 512);

  const font = uri(
    join(root, 'node_modules/@expo-google-fonts/sedgwick-ave-display/400Regular/SedgwickAveDisplay_400Regular.ttf'),
    'font/ttf',
  );
  // Same two layers as Welcome, without the ball: Google may read a cartoon ball as an app for children.
  await shot(
    join(play, 'feature-graphic-1024x500.png'),
    1024,
    500,
    `<style>@font-face{font-family:Tag;src:url(${font})}
      .city,.hoop,.name{position:absolute}
      .city{left:0;bottom:-20px;transform:scale(.6);transform-origin:bottom left}
      .hoop{right:0;top:16px;transform:scale(.5);transform-origin:top right}
      .name{left:52px;top:40px;font:212px/1.1 Tag;color:${PAINT.ink}}</style>
     <div class="city">${city(1720)}</div><div class="hoop">${hoop({ withBall: false })}</div><div class="name">Airball</div>`,
  );
}
await browser.close();
