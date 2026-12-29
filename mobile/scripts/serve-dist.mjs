#!/usr/bin/env node
// Serve the web export (dist/) with SPA fallback. No deps.
//   node scripts/serve-dist.mjs [dir] [port] [base]   (defaults: dist 8081; base is the folder it sits in, such as /All-Net-AI)
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(process.argv[2] || 'dist');
const port = Number(process.argv[3] || process.env.PORT || 8081);
const base = (process.argv[4] || '').replace(/\/$/, '');
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.ico': 'image/x-icon', '.svg': 'image/svg+xml', '.ttf': 'font/ttf', '.woff': 'font/woff', '.woff2': 'font/woff2', '.mp4': 'video/mp4' };

http
  .createServer((req, res) => {
    let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    if (base) {
      if (p !== base && !p.startsWith(`${base}/`)) return res.writeHead(404).end();
      p = p.slice(base.length) || '/';
    }
    let file = path.join(root, p);
    if (!file.startsWith(root)) return res.writeHead(403).end();
    if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      const html = path.join(root, p, 'index.html');
      file = fs.existsSync(html) ? html : path.join(root, 'index.html');
    }
    res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream' });
    fs.createReadStream(file).pipe(res);
  })
  .listen(port, () => console.log(`serving ${root} on http://localhost:${port}${base}/`));
