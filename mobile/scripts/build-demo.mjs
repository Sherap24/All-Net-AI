#!/usr/bin/env node
// Builds the public web demo: the sample session only, for a static host. Then checks that nothing else got in.
//   node scripts/build-demo.mjs [base]   (default /All-Net-AI, the folder GitHub Pages serves this repository from; / for a whole site)
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const out = path.join(root, 'dist-demo');
const base = `/${(process.argv[2] ?? '/All-Net-AI').replace(/^\/+|\/+$/g, '')}`.replace(/^\/$/, '');
if (!/^(\/[\w.-]+)*$/.test(base)) throw new Error(`Not a folder path: ${base}`);

fs.rmSync(out, { recursive: true, force: true });
// No .env file and no address from this computer may end up in a public build.
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith('EXPO_PUBLIC_') && k !== 'AIRBALL_BASE_URL'));
execFileSync(process.execPath, [path.join(root, 'node_modules/expo/bin/cli'), 'export', '-p', 'web', '--clear', '--output-dir', out], {
  cwd: root,
  stdio: 'inherit',
  env: { ...env, EXPO_NO_DOTENV: '1', EXPO_OFFLINE: '1', EXPO_PUBLIC_API_URL: 'none', EXPO_PUBLIC_DEMO: '1', ...(base ? { AIRBALL_BASE_URL: base } : {}) },
});

// Files copied from public/ do not know the folder.
const edit = (name, fn) => fs.writeFileSync(path.join(out, name), fn(fs.readFileSync(path.join(out, name), 'utf8')));
const about = 'A demo of Airball with made-up shots. No video is analyzed.';
edit('manifest.json', (s) => {
  const m = JSON.parse(s);
  return JSON.stringify({ ...m, name: 'Airball demo', description: about, id: `${base}/`, start_url: `${base}/`, scope: `${base}/`, icons: m.icons.map((i) => ({ ...i, src: base + i.src })) });
});
edit('index.html', (s) => {
  const done = s
    .replace('href="/manifest.json"', `href="${base}/manifest.json"`)
    .replace('href="/icons/', `href="${base}/icons/`)
    .replace(/<title>.*?<\/title>/, '<title>Airball demo (made-up data)</title>')
    .replace(/<meta name="description"[^>]*>/, '')
    .replace('</head>', `<meta name="description" content="${about}"></head>`);
  const lost = [...done.matchAll(/(?:href|src)="(\/[^"]*)"/g)].map((m) => m[1]).filter((u) => !u.startsWith(`${base}/`) || !fs.existsSync(path.join(out, u.slice(base.length))));
  if (lost.length) throw new Error(`index.html points at missing files: ${lost}`);
  return done;
});
// GitHub Pages answers an unknown path with this page, so links to inner screens open. .nojekyll keeps the _expo folder.
fs.copyFileSync(path.join(out, 'index.html'), path.join(out, '404.html'));
fs.writeFileSync(path.join(out, '.nojekyll'), '');

// What may be published. Pictures and videos must be the app's own drawn ones or come from a package, byte for byte.
const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]));
const hash = (f) => createHash('sha256').update(fs.readFileSync(f)).digest('hex');
const ours = new Set([...walk(path.join(root, 'assets')), ...walk(path.join(root, 'public'))].map(hash));
const problems = [];
for (const file of walk(out)) {
  const name = path.relative(out, file).split(path.sep).join('/');
  const ext = path.extname(name);
  if (['.html', '.js', '.json'].includes(ext)) {
    const s = fs.readFileSync(file, 'utf8');
    for (const [what, re] of [
      ['a path on this computer', new RegExp(root.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))],
      ['a key', /-----BEGIN [A-Z ]*PRIVATE KEY|AIza[\w-]{35}|gh[pousr]_\w{36}|github_pat_\w{20}|\bsk-[\w-]{20}|\bAKIA[A-Z0-9]{16}\b/],
      ['the feedback address', /script\.google\.com/],
    ]) if (re.test(s)) problems.push(`${name} holds ${what}`);
  } else if (['.mp4', '.jpg', '.png'].includes(ext)) {
    if (!name.startsWith('assets/node_modules/') && !ours.has(hash(file))) problems.push(`${name} is not one of the app's own pictures or clips`);
  } else if (!['.ttf', '.ico'].includes(ext) && name !== '.nojekyll') problems.push(`${name} should not be here`);
}
if (problems.length) throw new Error(`Not safe to publish:\n  ${problems.join('\n  ')}`);
console.log(`\nDemo ready in dist-demo (${walk(out).length} files). Look at it with:\n  node scripts/serve-dist.mjs dist-demo 8081 ${base}`);
